using System.Collections.Concurrent;
using System.Globalization;
using FFXIV_ACT_Plugin.Parse;
using Newtonsoft.Json.Linq;

class Bridge
{
    record Person(string Name, int World, int Job, int Level);

    public readonly Engine E;
    public readonly Server S;
    readonly ParseMediator parser;
    readonly BlockingCollection<(DateTime Time, string Line)> queue = new(200000);
    readonly Dictionary<string, Person> people = new();
    readonly object batchLock = new();
    List<string> batch = new();
    string zone = "";
    string me = "";
    string lastPlayer = "";
    bool lastCombat;
    bool lastGameCombat;
    bool? gameExists;

    public Func<bool>? Game;
    public Func<JObject?> Self = () => null;
    public int Lines;
    public int Errors;
    public string LastErr = "";

    public Bridge(Engine engine, Server server, ParseMediator parser)
    {
        E = engine;
        S = server;
        this.parser = parser;
        try
        {
            File.Delete(server.Root + "/state/zone.txt");
            File.Delete(server.Root + "/state/combat.txt");
        }
        catch (IOException) { }
        parser.LogFileChanged(false);
        engine.OnState = () => { };
        new Thread(ProcessLines) { IsBackground = true, Name = "bridge" }.Start();
        new Thread(SendEvents) { IsBackground = true, Name = "events" }.Start();
    }

    public int Pending => queue.Count;

    public void Push(DateTime time, string line) => queue.TryAdd((time, line));

    public static JObject PlayerJson(uint id, int level, string name, string job, long hp, long maxHp, long mp, long maxMp,
        JToken x, JToken y, JToken z, JToken rotation, JObject? jobDetail = null, string debugJob = "")
    {
        return new JObject
        {
            ["id"] = id,
            ["level"] = level,
            ["name"] = name,
            ["job"] = job,
            ["currentHP"] = hp,
            ["maxHP"] = maxHp,
            ["currentMP"] = mp,
            ["maxMP"] = maxMp,
            ["currentTP"] = 0,
            ["maxTP"] = 1000,
            ["currentGP"] = 0,
            ["maxGP"] = 0,
            ["currentCP"] = 0,
            ["maxCP"] = 0,
            ["debugJob"] = debugJob,
            ["currentShield"] = 0,
            ["pos"] = new JObject { ["x"] = x, ["y"] = y, ["z"] = z },
            ["rotation"] = rotation,
            ["jobDetail"] = jobDetail,
        };
    }

    public static string JobName(int job)
    {
        return job >= 0 && job < Engine.JobNames.Length ? Engine.JobNames[job].ToUpperInvariant() : "NONE";
    }

    public JObject? SelfFromLog()
    {
        if (me == "" || !people.TryGetValue(me, out var p))
            return null;
        return PlayerJson(Convert.ToUInt32(me, 16), p.Level, p.Name, JobName(p.Job), 100000, 100000, 10000, 10000, 0, 0, 0, 0);
    }

    void ProcessLines()
    {
        foreach (var (time, line) in queue.GetConsumingEnumerable())
        {
            Lines++;
            try
            {
                var fields = line.Split('|');
                E.Line(fields);
                E.Tick(time);
                parser.BeforeLogLineRead(false, time, line);
                TrackState(fields);
                if (S.Has("LogLine"))
                    S.Emit(new JObject { ["type"] = "LogLine", ["line"] = new JArray(fields), ["rawLine"] = line });
                if (S.Has("onLogEvent"))
                {
                    lock (batchLock)
                        batch.Add(line);
                }
            }
            catch (Exception e)
            {
                Errors++;
                LastErr = e.Message;
            }
        }
    }

    static uint Hex(string s) => uint.Parse(s, NumberStyles.HexNumber);

    static int HexOrZero(string s) => int.TryParse(s, NumberStyles.HexNumber, null, out var v) ? v : 0;

    void TrackState(string[] f)
    {
        switch (f[0])
        {
            case "01":
                if (f.Length <= 3)
                    break;
                zone = f[3];
                SaveZoneName();
                S.Emit(new JObject { ["type"] = "ChangeZone", ["zoneID"] = Hex(f[2]), ["zoneName"] = f[3] });
                S.Detail("onZoneChangedEvent", new JObject { ["zoneName"] = f[3] });
                break;
            case "02":
                if (f.Length <= 3)
                    break;
                me = f[2];
                S.Emit(new JObject { ["type"] = "ChangePrimaryPlayer", ["charID"] = Hex(f[2]), ["charName"] = f[3] });
                break;
            case "03":
                if (f.Length > 7 && f[2].StartsWith("10"))
                    people[f[2]] = new Person(f[3], HexOrZero(f[7]), HexOrZero(f[4]), HexOrZero(f[5]));
                break;
            case "11":
                SendParty(f);
                break;
            case "40":
                if (f.Length > 5)
                {
                    S.Emit(new JObject
                    {
                        ["type"] = "ChangeMap",
                        ["mapID"] = Hex(f[2]),
                        ["regionName"] = f[3],
                        ["placeName"] = f[4],
                        ["placeNameSub"] = f[5],
                    });
                }
                break;
        }
    }

    void SaveZoneName() => SaveState("zone.txt", zone);

    void SaveState(string name, string text)
    {
        try
        {
            var file = S.Root + "/state/" + name;
            File.WriteAllText(file + ".tmp", text);
            File.Move(file + ".tmp", file, true);
        }
        catch (IOException) { }
    }

    void SendParty(string[] f)
    {
        if (f.Length < 4 || !int.TryParse(f[2], out var partySize))
            return;
        var party = new JArray();
        for (int i = 3; i < f.Length && party.Count < 24; i++)
        {
            if (f[i].Length != 8 || !people.TryGetValue(f[i], out var p))
                continue;
            bool inParty = i - 3 < partySize;
            party.Add(new JObject
            {
                ["id"] = f[i],
                ["name"] = p.Name,
                ["worldId"] = p.World,
                ["job"] = p.Job,
                ["level"] = p.Level,
                ["inParty"] = inParty,
                ["partyType"] = inParty ? "Party" : "AllianceB",
            });
        }
        S.Emit(new JObject { ["type"] = "PartyChanged", ["party"] = party });
    }

    void SendEvents()
    {
        int tick = 0;
        while (true)
        {
            Thread.Sleep(100);
            tick++;
            try
            {
                SendStateEvents(tick);
            }
            catch (Exception e)
            {
                Errors++;
                LastErr = e.Message;
            }
        }
    }

    void SendStateEvents(int tick)
    {
        List<string>? lines = null;
        lock (batchLock)
        {
            if (batch.Count > 0)
            {
                lines = batch;
                batch = new();
            }
        }
        if (lines != null)
            S.Detail("onLogEvent", new JObject { ["logs"] = new JArray(lines) });

        bool reset = S.ResetState;
        if (reset)
            S.ResetState = false;

        bool exists = S.Game();
        if (reset || gameExists != exists)
        {
            gameExists = exists;
            S.Detail("onGameExistsEvent", new JObject { ["exists"] = exists });
            S.Detail("onGameActiveChangedEvent", new JObject { ["active"] = exists });
        }

        bool combat = E.InCombat;
        bool gameCombat = Game?.Invoke() ?? combat;
        if (reset || combat != lastCombat || gameCombat != lastGameCombat)
        {
            lastCombat = combat;
            lastGameCombat = gameCombat;
            SaveState("combat.txt", combat || gameCombat ? "1" : "0");
            S.Emit(new JObject { ["type"] = "InCombat", ["inACTCombat"] = combat, ["inGameCombat"] = gameCombat });
            S.Detail("onInCombatChangedEvent", new JObject { ["inACTCombat"] = combat, ["inGameCombat"] = gameCombat });
        }

        if (reset && zone != "")
            S.Detail("onZoneChangedEvent", new JObject { ["zoneName"] = zone });

        if (S.Has("onPlayerChangedEvent") && Self() is { } player)
        {
            var text = player.ToString();
            if (reset || text != lastPlayer)
            {
                lastPlayer = text;
                S.Detail("onPlayerChangedEvent", player);
            }
        }

        if (tick % 10 == 0 && S.Has("CombatData") && E.Cur != null)
            S.Emit(E.CombatData());
    }
}
