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

    /// 발음 나누기 · 구절 만들기가 끝날 때까지 (긴 곡 · DiffSinger 는 오래 걸린다)
    static async Task WaitPhonemized(UProject project) {
        var graph = OpenUtau.Core.Execution.AppSession.Current.WorkGraph;
        var deadline = DateTime.Now.AddMinutes(10);
        while (DateTime.Now < deadline) {
            var parts = project.parts.OfType<UVoicePart>().Where(p => p.notes.Count > 0).ToList();
            if (parts.All(p => p.PhonemesUpToDate && graph.TryGetRenderPhrases(p.Id, out var ph) && ph.Length > 0)) break;
            await Task.Delay(300);
        }
    }

    /// 음원에 없는 소리 → 바꿔 끼울 후보 (앞에 있는 것부터)
    static IEnumerable<string> Alternatives(string p) {
        if (p.EndsWith(" R")) {  // 줄 끝 숨 (음원마다 「a -」 · 「a-」 · 「a R」 로 이름이 다르다)
            string v = p[..^2];
            yield return v + " -";
            yield return v + "-";
            yield return v + " _";
        }
        if (p.StartsWith("- ")) yield return p[2..];  // 줄 첫소리 「- ga」 가 없으면 「ga」
        if (p.Contains("eui")) {  // 의 → 으이 · 이
            yield return p.Replace("eui", "ui");
            yield return p.Replace("eui", "i");
            yield return p.Replace("eui", "eu");
        }
        if (p.Length >= 3 && p.Contains('w') && !p.Contains(' ')) yield return p.Replace("w", "");  // 봐 → 바 (가까운 소리)
    }

    static int FixMissing(UProject project, USinger singer) {
        int n = 0;
        foreach (var part in project.parts.OfType<UVoicePart>()) {
            foreach (var ph in part.phonemes.Where(ph => ph.Error && ph.Parent != null).ToList()) {
                string alt = Alternatives(ph.phoneme ?? "").FirstOrDefault(a => singer.TryGetMappedOto(a, ph.Parent.tone, out _));
                if (alt == null) continue;
                ph.Parent.GetPhonemeOverride(ph.index).phoneme = alt;
                n++;
            }
        }
        return n;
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

        await WaitPhonemized(project);
        // 음원에 없는 소리는 렌더에서 빠진다 — 특히 줄 끝 「a R」 이 없으면 소리가 가장 클 때 뚝 끊겨 「툭」 잡음이 난다.
        // 음원에 있는 비슷한 소리(「a -」 등)로 바꿔 끼우고 다시 발음을 나눈다.
        int fixedCount = FixMissing(project, singer);
        if (fixedCount > 0) {
            project.ValidateFull();
            DocManager.Inst.ExecuteCmd(new LoadProjectNotification(project));
            project = DocManager.Inst.Project;
            await Task.Delay(500);
            await WaitPhonemized(project);
            if (!string.IsNullOrEmpty(ustxPath)) Ustx.Save(ustxPath, project);
        }
        int left = project.parts.OfType<UVoicePart>().Sum(p => p.phonemes.Count(ph => ph.Error));
        Console.Error.WriteLine($"phonemized (replaced {fixedCount}, still missing {left}), rendering");
        string dumpPath = Str(job, "dump");
        if (!string.IsNullOrEmpty(dumpPath)) {  // 진단: 음절마다 고른 음원 소리(oto) · 시각 · 못 찾은 소리
            var sb = new StringBuilder("lyric\ttone\tphoneme\toto\tpos_ms\tdur_ms\terror\n");
            foreach (var part in project.parts.OfType<UVoicePart>()) {
                foreach (var ph in part.phonemes) {
                    double a = project.timeAxis.TickPosToMsPos(part.position + ph.position);
                    double b = project.timeAxis.TickPosToMsPos(part.position + ph.End);
                    sb.Append($"{ph.Parent?.lyric}\t{ph.Parent?.tone}\t{ph.phoneme}\t{ph.oto?.Alias}\t{a:F0}\t{b - a:F0}\t{ph.Error}\n");
                }
            }
            File.WriteAllText(dumpPath, sb.ToString(), new UTF8Encoding(false));
        }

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
