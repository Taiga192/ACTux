// Packet and memory layouts follow OverlayPlugin (MIT, see third_party/OverlayPlugin-LICENSE.txt).
using System.Globalization;
using System.Text;
using FFXIV_ACT_Plugin.Memory.MemoryReader;

class Extra
{
    const int Ipc = 32;
    static readonly CultureInfo Inv = CultureInfo.InvariantCulture;
    static readonly HashSet<int> LoggedActorControls = new() { 0x31, 0x3E, 0x3F, 0xB8, 0x197, 0x19D, 0x834 };
    static readonly HashSet<int> LoggedActorControlSelf = new() { 0x20F, 0x210 };
    static readonly string[] PluginOpcodes =
    {
        "ActorCast", "Ability1", "Ability8", "Ability16", "Ability24", "Ability32", "ActorControl", "ActorControlSelf", "NpcSpawn",
    };

    readonly Out output;
    readonly Dictionary<int, string> opcodes = new();
    readonly Dictionary<uint, uint> fates = new();

    public int Errors;
    public string LastErr = "";
    public bool HasOpcodes;

    public Extra(Out output, IDictionary<string, ushort> pluginTable, string root, string version)
    {
        this.output = output;
        output.OnZone += ZoneChanged;
        var file = Path.Combine(root, "opcodes", "extra", version + ".txt");
        if (File.Exists(file))
        {
            HasOpcodes = true;
            foreach (var line in File.ReadAllLines(file))
            {
                var parts = line.Split('|');
                if (parts.Length == 2)
                    opcodes[Convert.ToInt32(parts[1], 16)] = parts[0];
            }
        }
        else
        {
            Console.WriteLine("extra lines: no OverlayPlugin opcodes for " + version + " (map effects, countdown, yells... will be missing)");
        }
        foreach (var name in PluginOpcodes)
        {
            if (pluginTable.TryGetValue(name, out var opcode))
                opcodes[opcode] = name;
        }
    }

    static ushort U2(byte[] b, int at) => BitConverter.ToUInt16(b, at);

    static uint U4(byte[] b, int at) => BitConverter.ToUInt32(b, at);

    static float F4(byte[] b, int at) => BitConverter.ToSingle(b, at);

    static float Coordinate(ushort value) => (float)(value * 3.0518043 * 0.0099999998 - 1000.0);

    static double Heading(ushort value) => value * 0.009587526 * 0.0099999998 - Math.PI;

    static string Text(byte[] b, int at, int max)
    {
        int end = at;
        while (end < at + max && end < b.Length && b[end] != 0)
            end++;
        return Encoding.UTF8.GetString(b, at, end - at);
    }

    static string Escaped(string text) => text.Replace("\r", "\\r").Replace("\n", "\\n");

    void Write(int type, DateTime time, string line) => output.WriteRaw(type, time, line);

    public void ZoneChanged()
    {
        lock (fates)
            fates.Clear();
    }

    public void Packet(long epochMs, byte[] m)
    {
        if (m.Length < 32 || !opcodes.TryGetValue(U2(m, 18), out var name))
            return;
        var time = DateTimeOffset.FromUnixTimeMilliseconds(epochMs).LocalDateTime;
        uint actor = U4(m, 4);
        bool Has(int bytes) => m.Length >= Ipc + bytes;
        try
        {
            switch (name)
            {
                case "ActorCast":
                    if (Has(30))
                    {
                        Write(263, time, string.Format(Inv, "{0:X8}|{1:X4}|{2:F3}|{3:F3}|{4:F3}|{5:F3}",
                            actor, U2(m, Ipc), Coordinate(U2(m, Ipc + 24)), Coordinate(U2(m, Ipc + 28)), Coordinate(U2(m, Ipc + 26)),
                            Heading(U2(m, Ipc + 16))));
                    }
                    break;
                case "Ability1":
                    if (Has(34))
                    {
                        Write(264, time, string.Format(Inv, "{0:X8}|{1:X4}|{2:X8}|0||||{3:F3}|{4:X8}",
                            actor, U4(m, Ipc + 8), U4(m, Ipc + 12), Heading(U2(m, Ipc + 26)), U4(m, Ipc)));
                    }
                    break;
                case "Ability8":
                    AbilityExtra(m, time, actor, 0x290);
                    break;
                case "Ability16":
                    AbilityExtra(m, time, actor, 0x4D0);
                    break;
                case "Ability24":
                    AbilityExtra(m, time, actor, 0x710);
                    break;
                case "Ability32":
                    AbilityExtra(m, time, actor, 0x950);
                    break;
                case "ActorControl":
                    if (Has(20) && LoggedActorControls.Contains(U2(m, Ipc)))
                    {
                        Write(273, time, $"{actor:X8}|{U2(m, Ipc):X4}|{U4(m, Ipc + 4):X}|{U4(m, Ipc + 8):X}|{U4(m, Ipc + 12):X}|{U4(m, Ipc + 16):X}");
                    }
                    break;
                case "ActorControlSelf":
                    ActorControlSelf(m, time, actor);
                    break;
                case "NpcSpawn":
                    if (m.Length > Ipc + 0x95)
                        Write(272, time, $"{actor:X8}|{U4(m, Ipc + 0x58):X8}|{U2(m, Ipc + 0x7C):X4}|{m[Ipc + 0x95]:X2}");
                    break;
                case "ActorMove":
                    if (Has(12) && actor >= 0x40000000)
                    {
                        Write(270, time, string.Format(Inv, "{0:X8}|{1:F4}|{2:X4}|{3:X4}|{4:F4}|{5:F4}|{6:F4}",
                            actor, Heading(U2(m, Ipc)), U2(m, Ipc + 2), U2(m, Ipc + 4),
                            Coordinate(U2(m, Ipc + 6)), Coordinate(U2(m, Ipc + 10)), Coordinate(U2(m, Ipc + 8))));
                    }
                    break;
                case "ActorSetPos":
                    if (Has(20))
                    {
                        Write(271, time, string.Format(Inv, "{0:X8}|{1:F4}|{2:X2}|{3:X2}|{4:F4}|{5:F4}|{6:F4}",
                            actor, Heading(U2(m, Ipc)), m[Ipc + 2], m[Ipc + 3], F4(m, Ipc + 8), F4(m, Ipc + 16), F4(m, Ipc + 12)));
                    }
                    break;
                case "NpcYell":
                    if (Has(14))
                        Write(266, time, $"{U4(m, Ipc):X8}|{U2(m, Ipc + 8):X4}|{U2(m, Ipc + 12):X4}");
                    break;
                case "BattleTalk2":
                    if (Has(40))
                    {
                        Write(267, time, $"{U4(m, Ipc):X8}|{U4(m, Ipc + 8):X8}|{U4(m, Ipc + 12):X4}|{U4(m, Ipc + 16):X4}|{U4(m, Ipc + 20)}|" +
                            $"{U4(m, Ipc + 24):X}|{U4(m, Ipc + 28):X}|{U4(m, Ipc + 32):X}|{U4(m, Ipc + 36):X}");
                    }
                    break;
                case "Countdown":
                    if (Has(59))
                        Write(268, time, $"{U4(m, Ipc + 16):X8}|{U2(m, Ipc + 20):X4}|{U2(m, Ipc + 22)}|{m[Ipc + 24]:X2}|{Text(m, Ipc + 27, 32)}");
                    break;
                case "CountdownCancel":
                    if (Has(56))
                        Write(269, time, $"{U4(m, Ipc + 16):X8}|{U2(m, Ipc + 20):X4}|{Text(m, Ipc + 24, 32)}");
                    break;
                case "MapEffect":
                    if (Has(11))
                        Write(257, time, $"{U4(m, Ipc):X8}|{U2(m, Ipc + 6):X4}{U2(m, Ipc + 4):X4}|{m[Ipc + 8]:X2}||");
                    break;
                case "MapEffect4":
                    MapEffects(m, time, 4);
                    break;
                case "MapEffect8":
                    MapEffects(m, time, 8);
                    break;
                case "MapEffect12":
                    MapEffects(m, time, 12);
                    break;
                case "RSVData":
                    ResourceValue(m, time);
                    break;
                case "CEDirector":
                    if (Has(16))
                        Write(259, time, $"{U4(m, Ipc):X8}|{U2(m, Ipc + 4):X4}|{m[Ipc + 8]:X2}|{m[Ipc + 10]:X2}|{m[Ipc + 12]:X2}");
                    break;
            }
        }
        catch (Exception e)
        {
            Errors++;
            LastErr = name + ": " + e.Message;
        }
    }

    void ActorControlSelf(byte[] m, DateTime time, uint actor)
    {
        if (m.Length >= Ipc + 32 && U2(m, Ipc) is 0x935 or 0x936 or 0x93E)
            Fate(m, time);
        if (m.Length < Ipc + 28)
            return;
        int category = U2(m, Ipc);
        if (LoggedActorControlSelf.Contains(category))
        {
            Write(274, time, $"{actor:X8}|{category:X4}|{U4(m, Ipc + 4):X}|{U4(m, Ipc + 8):X}|{U4(m, Ipc + 12):X}|" +
                $"{U4(m, Ipc + 16):X}|{U4(m, Ipc + 20):X}|{U4(m, Ipc + 24):X}");
        }
    }

    void Fate(byte[] m, DateTime time)
    {
        int category = U2(m, Ipc);
        uint fate = U4(m, Ipc + 4);
        uint progress = U4(m, Ipc + 8);
        lock (fates)
        {
            if (category == 0x935)
            {
                if (fates.ContainsKey(fate))
                    return;
                fates[fate] = 0;
            }
            else if (category == 0x936)
            {
                if (!fates.Remove(fate))
                    return;
            }
            else
            {
                if (fates.TryGetValue(fate, out var old) && old == progress)
                    return;
                fates[fate] = progress;
            }
        }
        var kind = category == 0x935 ? "Add" : category == 0x936 ? "Remove" : "Update";
        Write(258, time, $"{kind}|{U2(m, Ipc + 2):X4}|{fate:X8}|{progress:X8}|{U4(m, Ipc + 12):X8}|{U4(m, Ipc + 16):X8}|" +
            $"{U4(m, Ipc + 20):X8}|{U4(m, Ipc + 24):X8}|{U4(m, Ipc + 28):X8}");
    }

    void ResourceValue(byte[] m, DateTime time)
    {
        if (m.Length < Ipc + 0x34)
            return;
        int length = BitConverter.ToInt32(m, Ipc);
        if (length < 0 || length > 0x404 || m.Length < Ipc + 0x34 + length)
            return;
        Write(262, time, $"en|{length:X8}|{Escaped(Text(m, Ipc + 4, 0x30))}|{Escaped(Text(m, Ipc + 0x34, length))}");
    }

    void AbilityExtra(byte[] m, DateTime time, uint actor, int targetPosition)
    {
        if (m.Length < targetPosition + 6)
            return;
        Write(264, time, string.Format(Inv, "{0:X8}|{1:X4}|{2:X8}|1|{3:F3}|{4:F3}|{5:F3}|{6:F3}|{7:X8}",
            actor, U4(m, 40), U4(m, 44), Coordinate(U2(m, targetPosition)), Coordinate(U2(m, targetPosition + 4)),
            Coordinate(U2(m, targetPosition + 2)), Heading(U2(m, 58)), U4(m, 32)));
    }

    void MapEffects(byte[] m, DateTime time, int max)
    {
        if (m.Length < Ipc + 2 + max * 5)
            return;
        int count = U2(m, Ipc);
        for (int i = 0; i < count && i < max; i++)
        {
            var flags = U2(m, Ipc + 2 + max * 2 + i * 2);
            var location = U2(m, Ipc + 2 + i * 2);
            Write(257, time, $"|{flags:X4}{location:X4}|{m[Ipc + 2 + max * 4 + i]:X2}||");
        }
    }
}

class ExtraMemory
{
    const int CombatantSize = 0x27D0;
    const int MobSlots = 629;
    const uint NoActor = 0xE0000000;

    record Field(string Name, int Offset, char Kind);

    static readonly Field[] Fields =
    {
        new("BNpcID", 0x84, 'X'), new("BNpcNameID", 0x2338, 'X'), new("CastBuffID", 0x2794, 'u'), new("CastDurationCurrent", 0x27C4, 'f'),
        new("CastDurationMax", 0x27C8, 'f'), new("CastGroundTargetX", 0x27B0, 'f'), new("CastGroundTargetY", 0x27B8, 'f'),
        new("CastGroundTargetZ", 0x27B4, 'f'), new("CastTargetID", 0x27A0, 'X'), new("CurrentMP", 0x1B4, 'i'), new("CurrentWorldID", 0x2360, 'w'),
        new("Heading", 0xC0, 'f'), new("IsCasting1", 0x2790, '1'), new("IsCasting2", 0x2791, 'b'), new("Job", 0x1CA, 'b'), new("Level", 0x1CB, 'b'),
        new("MaxHP", 0x1B0, 'H'), new("MaxMP", 0x1B8, 'i'), new("ModelStatus", 0x118, 'i'), new("Name", 0x30, 's'), new("NPCTargetID", 0x2308, 'X'),
        new("OwnerID", 0x88, 'O'), new("PCTargetID", 0xDD0, 'X'), new("PosX", 0xB0, 'f'), new("PosY", 0xB8, 'f'), new("PosZ", 0xB4, 'f'),
        new("Radius", 0xD0, 'f'), new("Status", 0x98, 'b'), new("TransformationId", 0x1C4, 'h'), new("Type", 0x90, 'b'), new("WeaponId", 0xCF0, 'b'),
        new("WorldID", 0x2362, 'w'),
    };

    static readonly string[] FastFields = { "BNpcNameID", "TransformationId", "WeaponId", "NPCTargetID", "PCTargetID", "ModelStatus" };
    static readonly string[] SlowFields = { "OwnerID", "Type", "Status", "Name", "Radius", "BNpcID", "CurrentMP", "IsCasting1" };
    static readonly CultureInfo Inv = CultureInfo.InvariantCulture;

    class Snapshot
    {
        public DateTime Time;
        public Dictionary<string, string> Values = new();
        public float X, Y, Z, Heading;
    }

    readonly Out output;
    readonly IReadMemory memory;
    readonly IntPtr mobArray;
    readonly IntPtr combatFlag;
    readonly Func<bool> parserCombat;
    readonly Func<DateTime> now;
    readonly Dictionary<uint, Snapshot> known = new();

    public volatile bool InGame;
    public string LastErr = "";

    public ExtraMemory(Out output, IReadMemory memory, IntPtr mobArray, long baseAddress, int size, string exe, Func<bool> parserCombat, Func<DateTime> now)
    {
        this.output = output;
        this.memory = memory;
        this.mobArray = mobArray;
        this.parserCombat = parserCombat;
        this.now = now;
        var hits = Sig.Rip(exe, baseAddress, "74??803D??????????74??488B03488BCBFF50", -15, 1).Distinct().ToList();
        if (hits.Count >= 1 && hits[0] > baseAddress && hits[0] < baseAddress + size)
            combatFlag = (IntPtr)hits[0];
        var found = combatFlag == IntPtr.Zero ? "not found (using parser combat state)" : "0x" + combatFlag.ToString("x");
        Console.WriteLine($"in-combat flag: {found} ({hits.Count} match)");
    }

    bool HasFlag => combatFlag != IntPtr.Zero;

    public void Start()
    {
        new Thread(Run) { IsBackground = true, Name = "extramem" }.Start();
    }

    void Run()
    {
        bool first = true, lastParser = false, lastGame = false;
        while (true)
        {
            Thread.Sleep(20);
            try
            {
                bool game;
                if (HasFlag)
                {
                    var flag = new byte[1];
                    memory.ReadBuffer(combatFlag, flag, 1);
                    game = flag[0] != 0;
                }
                else
                {
                    game = parserCombat();
                }
                bool parser = parserCombat();
                if (first || parser != lastParser || game != lastGame)
                {
                    int parserChanged = first || parser != lastParser ? 1 : 0;
                    int gameChanged = first || game != lastGame ? 1 : 0;
                    output.WriteRaw(260, now(), $"{(parser ? 1 : 0)}|{(game ? 1 : 0)}|{parserChanged}|{gameChanged}");
                    first = false;
                    lastParser = parser;
                    lastGame = game;
                }
                InGame = game;
                Poll(game);
            }
            catch (Exception e)
            {
                LastErr = e.Message;
            }
        }
    }

    static string Value(Field field, byte[] m, byte type)
    {
        int at = field.Offset;
        return field.Kind switch
        {
            'X' => BitConverter.ToUInt32(m, at).ToString("X"),
            'O' => (BitConverter.ToUInt32(m, at) is var owner && owner == NoActor ? 0 : owner).ToString("X"),
            'u' => BitConverter.ToUInt32(m, at).ToString(Inv),
            'i' => BitConverter.ToInt32(m, at).ToString(Inv),
            'H' => type is 1 or 2 ? BitConverter.ToInt32(m, at).ToString(Inv) : "0",
            'h' => BitConverter.ToInt16(m, at).ToString(Inv),
            'w' => BitConverter.ToUInt16(m, at).ToString(Inv),
            'b' => m[at].ToString(Inv),
            '1' => (m[at] & 1).ToString(Inv),
            's' => Name(m, at),
            _ => BitConverter.ToSingle(m, at).ToString("F4", Inv),
        };
    }

    static string Name(byte[] m, int at)
    {
        int end = at;
        while (end < at + 64 && m[end] != 0)
            end++;
        return Encoding.UTF8.GetString(m, at, end - at).Replace("|", "").Replace("\r", "").Replace("\n", "");
    }

    static bool IsDefault(Field field, byte[] m, string value)
    {
        return field.Kind switch
        {
            'f' => BitConverter.ToSingle(m, field.Offset) == 0,
            's' => false,
            _ => value == "0",
        };
    }

    static Dictionary<string, string> ReadAll(byte[] m, byte type) => Fields.ToDictionary(f => f.Name, f => Value(f, m, type));

    static string Pairs(IEnumerable<Field> fields, Dictionary<string, string> values)
    {
        return string.Concat(fields.Select(f => "|" + f.Name + "|" + values[f.Name]));
    }

    void Poll(bool combat)
    {
        var time = DateTime.Now;
        var pointers = new byte[8 * MobSlots];
        memory.ReadBuffer(mobArray, pointers, pointers.Length);
        var seen = new HashSet<uint>();
        for (int i = 0; i < MobSlots; i++)
        {
            long address = BitConverter.ToInt64(pointers, i * 8);
            if (address == 0)
                continue;
            var m = new byte[CombatantSize];
            memory.ReadBuffer((IntPtr)address, m, CombatantSize);
            uint id = BitConverter.ToUInt32(m, 0x78);
            if (id == 0 || id == NoActor || !seen.Add(id))
                continue;
            Update(id, m, time, combat);
        }
        foreach (var id in known.Keys.Where(k => !seen.Contains(k)).ToList())
        {
            known.Remove(id);
            output.WriteRaw(261, now(), $"Remove|{id:X8}");
        }
    }

    void Update(uint id, byte[] m, DateTime time, bool combat)
    {
        byte type = m[0x90];
        float x = BitConverter.ToSingle(m, 0xB0);
        float y = BitConverter.ToSingle(m, 0xB8);
        float z = BitConverter.ToSingle(m, 0xB4);
        float heading = BitConverter.ToSingle(m, 0xC0);

        if (!known.TryGetValue(id, out var previous))
        {
            var values = ReadAll(m, type);
            known[id] = new Snapshot { Time = time, Values = values, X = x, Y = y, Z = z, Heading = heading };
            output.WriteRaw(261, now(), $"Add|{id:X8}" + Pairs(Fields.Where(f => !IsDefault(f, m, values[f.Name])), values));
            return;
        }

        double elapsed = (time - previous.Time).TotalMilliseconds;
        bool moved = false;
        if (elapsed > (combat ? 250 : 1250))
        {
            if (x != previous.X || y != previous.Y || z != previous.Z)
            {
                var distance = Math.Pow(x - previous.X, 2) + Math.Pow(y - previous.Y, 2) + Math.Pow(z - previous.Z, 2);
                moved = distance > (combat ? 25 : 225);
            }
            else if (heading != previous.Heading && combat)
            {
                double turn = heading - previous.Heading;
                turn += Math.Abs(turn > Math.PI ? -2 * Math.PI : turn < -Math.PI ? 2 * Math.PI : 0);
                moved = turn >= Math.PI / 4;
            }
        }
        if (!moved && elapsed < (combat ? 0 : 1000))
            return;

        var current = ReadAll(m, type);
        bool changed = moved
            || FastFields.Any(k => current[k] != previous.Values[k])
            || elapsed >= (combat ? 1000 : 5000) && SlowFields.Any(k => current[k] != previous.Values[k]);
        if (!changed)
            return;
        var differences = Fields.Where(f => current[f.Name] != previous.Values[f.Name]
            || moved && f.Name is "PosX" or "PosY" or "PosZ" or "Heading").ToList();
        known[id] = new Snapshot { Time = time, Values = current, X = x, Y = y, Z = z, Heading = heading };
        output.WriteRaw(261, now(), $"Change|{id:X8}" + Pairs(differences, current));
    }
}
