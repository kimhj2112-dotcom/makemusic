// OpenUtau 를 화면 없이 돌린다 (makemusic 「OpenUtau 목소리」).
//   OuRender list  <음원폴더>                      → 설치된 음원 · 한국어 발음기 목록 (JSON, 표준 출력)
//   OuRender render <job.json>                     → MIDI(가사 포함) 또는 .ustx 를 고른 음원으로 불러 목소리 WAV 를 만든다
// job.json: {"singers": 음원폴더, "input": score.mid|.ustx, "singer": 음원 id, "phonemizer": 발음기 id(비우면 음원 기본),
//            "out": 목소리.wav, "ustx": 저장할 .ustx(선택 — OpenUtau 에서 열어 다듬을 수 있게)}
using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using OpenUtau.Api;
using OpenUtau.Classic;
using OpenUtau.Core;
using OpenUtau.Core.Format;
using OpenUtau.Core.Ustx;
using OpenUtau.Core.Util;

static class Program {
    // OpenUtau 는 문서 명령을 「화면 스레드」에서만 받는다 → 이 프로그램의 첫 스레드가 그 노릇을 한다.
    static readonly BlockingCollection<Action> queue = new();
    static readonly List<string> errors = new();

    static int Main(string[] args) {
        Console.OutputEncoding = new UTF8Encoding(false);
        Encoding.RegisterProvider(CodePagesEncodingProvider.Instance);
        if (args.Length < 2 || (args[0] != "list" && args[0] != "render")) {
            Console.Error.WriteLine("usage: OuRender list <singers dir> | OuRender render <job.json>");
            return 2;
        }
        var main = Thread.CurrentThread;
        SynchronizationContext.SetSynchronizationContext(new QueueContext());
        var scheduler = TaskScheduler.FromCurrentSynchronizationContext();
        int code = 1;
        Task.Factory.StartNew(async () => {
            try {
                code = args[0] == "list" ? List(args[1], main, scheduler) : await Render(args[1], main, scheduler);
            } catch (Exception e) {
                Console.Error.WriteLine("ERROR " + e.Message);
                Console.Error.WriteLine(e);
                code = 1;
            } finally {
                queue.CompleteAdding();
            }
        }, CancellationToken.None, TaskCreationOptions.None, scheduler);
        foreach (var a in queue.GetConsumingEnumerable()) {
            a();
        }
        try { OpenUtau.Core.Execution.AppSession.Shutdown(); } catch { }
        return code;
    }

    sealed class QueueContext : SynchronizationContext {
        public override void Post(SendOrPostCallback d, object state) {
            try { queue.Add(() => d(state)); } catch (InvalidOperationException) { }
        }
        public override void Send(SendOrPostCallback d, object state) => Post(d, state);
    }

    sealed class Errors : ICmdSubscriber {
        public void OnNext(UCommand cmd, bool isUndo) {
            if (cmd is ErrorMessageNotification n) {
                lock (errors) errors.Add(n.message + (n.e != null ? ": " + n.e.Message : ""));
                Console.Error.WriteLine("OpenUtau: " + n.message + " " + n.e);
            }
        }
    }

    static void Init(string singersDir, Thread main, TaskScheduler scheduler) {
        if (!string.IsNullOrEmpty(singersDir)) {
            Directory.CreateDirectory(singersDir);
            Preferences.Default.AdditionalSingerPath = Path.GetFullPath(singersDir);
            Preferences.Default.InstallToAdditionalSingersPath = true;
        }
        Preferences.Default.SkipRenderingMutedTracks = true;
        ToolsManager.Inst.Initialize();
        DocManager.Inst.Initialize(main, scheduler);
        DocManager.Inst.PostOnUIThread = a => { try { queue.Add(a); } catch (InvalidOperationException) { } };
        DocManager.Inst.AddSubscriber(new Errors());
        SingerManager.Inst.Initialize();
    }

    static IEnumerable<PhonemizerFactory> KoreanPhonemizers() =>
        PhonemizerFactory.GetAll().Where(f => (f.language ?? "").ToUpperInvariant() == "KO");

    static int List(string singersDir, Thread main, TaskScheduler scheduler) {
        Init(singersDir, main, scheduler);
        var singers = SingerManager.Inst.Singers.Values.OrderBy(s => s.LocalizedName).Select(s => new Dictionary<string, object> {
            ["id"] = s.Id,
            ["name"] = s.LocalizedName,
            ["type"] = s.SingerType.ToString(),
            ["author"] = s.Author ?? "",
            ["location"] = s.Location ?? "",
            ["phonemizer"] = GuessPhonemizer(s)?.Id ?? "",
        }).ToList();
        var phonemizers = KoreanPhonemizers().Select(f => new Dictionary<string, object> {
            ["id"] = f.Id, ["name"] = f.name, ["tag"] = f.tag,
        }).ToList();
        Console.WriteLine(JsonSerializer.Serialize(new { singers, phonemizers }));
        return 0;
    }

    /// 음원이 정한 기본 발음기 → 없으면 음원 종류에 맞는 한국어 발음기.
    static PhonemizerFactory GuessPhonemizer(USinger s) {
        var all = PhonemizerFactory.GetAll();
        if (!string.IsNullOrEmpty(s.DefaultPhonemizer)) {
            var f = all.FirstOrDefault(x => x.Id == s.DefaultPhonemizer || x.type.Name == s.DefaultPhonemizer);
            if (f != null) return f;
        }
        string want = s.SingerType switch {
            USingerType.DiffSinger => "DiffSingerKoreanPhonemizer",
            USingerType.Enunu => "EnunuKoreanPhonemizer",
            _ => "KoreanCVVCPhonemizer",
        };
        return all.FirstOrDefault(x => x.type.Name == want) ?? KoreanPhonemizers().FirstOrDefault();
    }

    static string Str(JsonElement j, string k) => j.TryGetProperty(k, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() : "";

    static async Task<int> Render(string jobPath, Thread main, TaskScheduler scheduler) {
        var job = JsonDocument.Parse(File.ReadAllText(jobPath, Encoding.UTF8)).RootElement;
        Init(Str(job, "singers"), main, scheduler);
        string input = Str(job, "input"), outPath = Str(job, "out"), ustxPath = Str(job, "ustx");
        string singerId = Str(job, "singer"), phId = Str(job, "phonemizer");
        if (!SingerManager.Inst.Singers.TryGetValue(singerId, out var singer)) {
            singer = SingerManager.Inst.Singers.Values.FirstOrDefault(s => s.LocalizedName == singerId || s.Name == singerId);
        }
        if (singer == null) {
            Console.Error.WriteLine($"ERROR 음원을 찾지 못했어요: {singerId}");
            return 3;
        }
        singer.EnsureLoaded();
        if (!singer.Loaded) {
            Console.Error.WriteLine($"ERROR 음원을 불러오지 못했어요: {singer.LocalizedName} {string.Join("; ", singer.Errors ?? new List<string>())}");
            return 3;
        }
        var factory = string.IsNullOrEmpty(phId) ? GuessPhonemizer(singer) : PhonemizerFactory.GetAll().FirstOrDefault(f => f.Id == phId);
        if (factory == null) {
            Console.Error.WriteLine($"ERROR 발음기를 찾지 못했어요: {phId}");
            return 3;
        }
        Console.Error.WriteLine($"singer={singer.LocalizedName} ({singer.SingerType}) phonemizer={factory.name}");

        UProject project = input.EndsWith(".ustx", StringComparison.OrdinalIgnoreCase) ? Ustx.Load(input) : MidiWriter.LoadProject(input);
        var voiceParts = project.parts.OfType<UVoicePart>().ToList();
        if (voiceParts.Count == 0 || voiceParts.All(p => p.notes.Count == 0)) {
            Console.Error.WriteLine("ERROR 악보에 음표가 없어요");
            return 4;
        }
        foreach (var track in project.tracks) {
            track.Singer = singer;
            track.Phonemizer = factory.Create();
            track.RendererSettings.renderer = null; // 음원 종류에 맞는 기본 렌더러
        }
        project.ValidateFull();
        DocManager.Inst.ExecuteCmd(new LoadProjectNotification(project));
        project = DocManager.Inst.Project;

        if (!string.IsNullOrEmpty(ustxPath)) {
            Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(ustxPath)));
            Ustx.Save(ustxPath, project);
        }

        // 발음 나누기 · 구절 만들기가 끝날 때까지 (긴 곡 · DiffSinger 는 오래 걸린다)
        var graph = OpenUtau.Core.Execution.AppSession.Current.WorkGraph;
        var deadline = DateTime.Now.AddMinutes(10);
        while (DateTime.Now < deadline) {
            var parts = project.parts.OfType<UVoicePart>().Where(p => p.notes.Count > 0).ToList();
            if (parts.All(p => graph.TryGetRenderPhrases(p.Id, out var ph) && ph.Length > 0)) break;
            await Task.Delay(300);
        }
        Console.Error.WriteLine("phonemized, rendering");

        Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(outPath)));
        if (File.Exists(outPath)) File.Delete(outPath);
        await PlaybackManager.Inst.RenderMixdown(project, outPath);
        await Task.Delay(200);
        if (!File.Exists(outPath) || new FileInfo(outPath).Length < 1000) {
            lock (errors) Console.Error.WriteLine("ERROR 목소리를 만들지 못했어요. " + string.Join(" / ", errors));
            return 5;
        }
        Console.WriteLine(JsonSerializer.Serialize(new { @out = outPath, singer = singer.LocalizedName, phonemizer = factory.name }));
        return 0;
    }
}
