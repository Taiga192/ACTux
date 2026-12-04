using System.Diagnostics;
using FFXIV_ACT_Plugin.Common;
using FFXIV_ACT_Plugin.Parse;

class StatsWrap : Wrap, IActWrapper
{
    public readonly Dictionary<string, int> Kinds = new();
    public readonly Dictionary<string, string> Samples = new();
    public readonly Dictionary<string, int> Zones = new();
    public readonly Dictionary<string, long> Commands = new();
    public int Actions;

    bool IActWrapper.SetEncounter(DateTime time, string attacker, string victim) => true;

    bool IActWrapper.InCombat => true;

    void IActWrapper.AddCombatAction(int swingType, bool critical, string special, long damage, DateTime time, int sort,
        string ability, string attacker, string damageType, string victim, Dictionary<string, object> tags)
    {
        Actions++;
        var kind = $"{swingType}|{damageType}|{(damage < 0 ? damage.ToString() : "n")}";
        Kinds[kind] = Kinds.GetValueOrDefault(kind) + 1;
        if (Samples.ContainsKey(kind))
            return;
        var who = (attacker.Length > 0 ? attacker[0] + "***" : "-") + (attacker.Contains('(') ? "(owner)" : "");
        var tagText = string.Join(",", (tags ?? new()).Select(x =>
            x.Key + "=" + (x.Key.Contains("Name") ? "~" : x.Value) + ":" + x.Value?.GetType().Name));
        Samples[kind] = $"crit={critical} special='{special}' dmg={damage} at='{ability}' atk={who} tags={tagText}";
    }

    void IActWrapper.ChangeZone(string zone) => Zones[zone] = Zones.GetValueOrDefault(zone) + 1;

    void IActWrapper.ActCommands(string command) => Commands[command] = Commands.GetValueOrDefault(command) + 1;

    void IActWrapper.EndCombat(bool export) => Commands["EndCombat"] = Commands.GetValueOrDefault("EndCombat") + 1;
}

static class ParseFile
{
    static DateTime LineTime(string line) => DateTime.Parse(line.Substring(line.IndexOf('|') + 1, 33));

    public static int Run(string file, Engine? engine = null, Action<string, string[]>? onLine = null, Action<ParseMediator>? simulate = null)
    {
        var di = new Mini();
        di.Put(typeof(IServiceProvider), di);
        var stats = new StatsWrap();
        di.Put(typeof(IActWrapper), engine != null ? new EngineWrap(engine) : stats);
        di.Put(typeof(IBenchmarkRepository), new Bench());
        Plugin.OfflineSettings(di);
        var parser = Plugin.BuildParser(di);
        if (simulate != null)
        {
            simulate(parser);
            return 0;
        }

        parser.LogFileChanged(false);
        var watch = Stopwatch.StartNew();
        int lines = 0, errors = 0;
        var reported = new HashSet<string>();
        foreach (var line in File.ReadLines(file))
        {
            if (line.Length < 30)
                continue;
            lines++;
            onLine?.Invoke(line, line.Split('|'));
            try
            {
                parser.BeforeLogLineRead(false, LineTime(line), line);
            }
            catch (Exception e)
            {
                errors++;
                var inner = e;
                while (inner.InnerException != null)
                    inner = inner.InnerException;
                if (reported.Count < 4 && reported.Add(inner.Message))
                    Console.WriteLine("ERR " + inner);
            }
        }

        if (engine != null)
        {
            engine.End();
            Console.WriteLine($"{lines} lines, errors {errors}, encounters {engine.History.Count}");
            return 0;
        }

        Console.WriteLine($"{lines} lines in {watch.ElapsedMilliseconds} ms, errors {errors}, combat actions {stats.Actions}");
        foreach (var kind in stats.Kinds.OrderByDescending(k => k.Value).Take(45))
            Console.WriteLine($"{kind.Value,7} {kind.Key}  {stats.Samples[kind.Key]}");
        Console.WriteLine("zones " + string.Join(", ", stats.Zones));
        Console.WriteLine("cmds " + string.Join(", ", stats.Commands.Take(8)));
        return 0;
    }

    public static int Encounters(string file)
    {
        var engine = new Engine();
        if (Environment.GetEnvironmentVariable("ACT_HISTORY") is { } historyFile)
            engine.OnEnded = j => File.AppendAllText(historyFile, j.ToString(Newtonsoft.Json.Formatting.None) + "\n");
        Run(file, engine, (_, f) =>
        {
            if (f.Length > 1 && DateTime.TryParse(f[1], out var time))
                engine.Tick(time);
            engine.Line(f);
        });

        bool rawDamage = Environment.GetEnvironmentVariable("ACT_RAWDMG") != null;
        foreach (var encounter in engine.History.OrderByDescending(x => x.Seconds).Take(8))
        {
            engine.Cur = encounter;
            var data = engine.CombatData();
            var summary = data["Encounter"]!;
            var people = ((Newtonsoft.Json.Linq.JObject)data["Combatant"]!).Properties().Select(p =>
            {
                var who = p.Name == "YOU" ? "YOU" : p.Name == "Limit Break" ? "LB" : "*";
                return $"{who}/{p.Value["Job"]}={(rawDamage ? p.Value["damage"] : p.Value["ENCDPS"])}";
            });
            Console.WriteLine($"{encounter.Start:HH:mm:ss} {summary["duration"]} {summary["title"]} @ {encounter.Zone} " +
                $"end {encounter.Last:HH:mm:ss} total {summary["damage"]} dps {summary["encdps"]} deaths {summary["deaths"]} | " +
                string.Join(" ", people));
        }
        return 0;
    }
}

static class Simulate
{
    static readonly HashSet<string> StateLines = new() { "01", "02", "03", "11", "40" };

    public static int Run(string root, string file, string from, string to, double speed)
    {
        var engine = new Engine();
        return ParseFile.Run(file, engine, null, parser => Play(root, file, from, to, speed, engine, parser));
    }

    static void Play(string root, string file, string from, string to, double speed, Engine engine, ParseMediator parser)
    {
        var server = new Server(engine, root, Settings.Port(), Path.Combine(root, "state", "cactbot_user"));
        if (!server.Start())
            return;
        var bridge = new Bridge(engine, server, parser);
        bridge.Self = bridge.SelfFromLog;
        DateTime start = default;
        var watch = Stopwatch.StartNew();
        Console.WriteLine("simulating");
        foreach (var line in File.ReadLines(file))
        {
            if (line.Length < 30)
                continue;
            var clock = line.Substring(line.IndexOf('|') + 12, 8);
            var time = DateTime.Parse(line.Substring(line.IndexOf('|') + 1, 33));
            if (clock.CompareTo(from) < 0)
            {
                if (StateLines.Contains(line[..2]))
                    bridge.Push(time, line);
                continue;
            }
            if (clock.CompareTo(to) > 0)
                break;
            if (start == default)
            {
                while (bridge.Pending > 0)
                    Thread.Sleep(20);
                while (server.Clients == 0 && watch.Elapsed.TotalSeconds < 40)
                    Thread.Sleep(50);
                Thread.Sleep(int.Parse(Environment.GetEnvironmentVariable("ACT_WAIT") ?? "0"));
                start = time;
                watch.Restart();
            }
            var due = (time - start).TotalSeconds / speed;
            while (watch.Elapsed.TotalSeconds < due)
                Thread.Sleep(5);
            bridge.Push(time, line);
        }
        Thread.Sleep(4000);
        var data = engine.CombatData();
        Console.WriteLine($"sim done lines {bridge.Lines} errors {bridge.Errors} {bridge.LastErr} clients {server.Clients} total {data["Encounter"]!["damage"]}");
    }
}
