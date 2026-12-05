// Port of OverlayPlugin's memory processors (Target70, Enmity60, Aggro60, EnmityHud73, Combatant75, ContentFinderSettings71,
// JobGauge74), MIT, see third_party/OverlayPlugin-LICENSE.txt.
using System.Globalization;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using FFXIV_ACT_Plugin.Memory.MemoryReader;
using Newtonsoft.Json.Linq;
using RainbowMage.OverlayPlugin.MemoryProcessors.JobGauge;

static class Sig
{
    static readonly Dictionary<string, byte[]> Executables = new();

    static int[] ParsePattern(string pattern)
    {
        pattern = pattern.ToUpperInvariant();
        return Enumerable.Range(0, pattern.Length / 2)
            .Select(i => pattern.Substring(i * 2, 2))
            .Select(x => x == "??" ? -1 : Convert.ToInt32(x, 16))
            .ToArray();
    }

    public static List<long> Rip(string exe, long baseAddress, string pattern, int offset = 0, int ripOffset = 0)
    {
        byte[] image;
        lock (Executables)
        {
            if (!Executables.TryGetValue(exe, out image!))
            {
                image = File.ReadAllBytes(exe);
                Executables[exe] = image;
            }
        }

        var bytes = ParsePattern(pattern);
        int n = bytes.Length;
        var hits = new List<long>();
        int pe = BitConverter.ToInt32(image, 60);
        int sections = BitConverter.ToUInt16(image, pe + 6);
        int section = pe + 24 + BitConverter.ToUInt16(image, pe + 20);
        for (int s = 0; s < sections; s++, section += 40)
        {
            bool executable = (BitConverter.ToUInt32(image, section + 36) & 0x20000000) != 0;
            if (!executable)
                continue;
            int virtualAddress = BitConverter.ToInt32(image, section + 12);
            int rawSize = BitConverter.ToInt32(image, section + 16);
            int rawStart = BitConverter.ToInt32(image, section + 20);
            int end = Math.Min(rawStart + rawSize, image.Length) - n - Math.Max(0, offset) - 4;
            for (int i = rawStart; i < end; i++)
            {
                if (bytes[0] >= 0 && image[i] != bytes[0])
                    continue;
                int k = 1;
                while (k < n && (bytes[k] < 0 || bytes[k] == image[i + k]))
                    k++;
                if (k < n)
                    continue;
                int operand = i + n + offset;
                hits.Add(baseAddress + virtualAddress + (operand - rawStart) + 4 + ripOffset + BitConverter.ToInt32(image, operand));
            }
        }
        return hits;
    }
}

class EnmityMem
{
    const int CombatantSize = 0x27D0;
    const int MobSlots = 629;
    static readonly CultureInfo Inv = CultureInfo.InvariantCulture;

    readonly IReadMemory memory;
    readonly IntPtr mobArray;
    IntPtr hudList;
    DateTime hudChecked;

    public readonly IntPtr Target, Enmity, Aggro, Hud;
    public string Status = "";

    public EnmityMem(IReadMemory memory, IntPtr mobArray, long baseAddress, string exe)
    {
        this.memory = memory;
        this.mobArray = mobArray;
        Target = Single("target", Sig.Rip(exe, baseAddress, "E8????????483BC374??488D0D"));
        var enmity = Single("enmity", Sig.Rip(exe, baseAddress, "83f9ff7412448b048e8bd3488d0d"));
        Enmity = enmity == IntPtr.Zero ? enmity : enmity - 2608;
        Aggro = enmity == IntPtr.Zero ? enmity : enmity - 2336;
        Hud = Single("enmityHud", Sig.Rip(exe, baseAddress, "488B8F????????48895C24??48896C24??488B2D"));
        Console.WriteLine("enmity/target memory: " + (Status.Length == 0 ? "found" : Status));
    }

    IntPtr Single(string name, List<long> hits)
    {
        if (hits.Count == 1)
            return (IntPtr)hits[0];
        Status += $"{name}: {hits.Count} matches; ";
        return IntPtr.Zero;
    }

    byte[] Read(IntPtr address, int length)
    {
        var buffer = new byte[length];
        memory.ReadBuffer(address, buffer, length);
        return buffer;
    }

    IntPtr Pointer(IntPtr address)
    {
        return address == IntPtr.Zero ? IntPtr.Zero : (IntPtr)BitConverter.ToInt64(Read(address, 8), 0);
    }

    public sealed class C
    {
        public byte[] m = null!;
        public uint ID => U(0x78);
        public byte Type => m[0x90];
        public uint OwnerID => U(0x88) is var owner && owner == 0xE0000000 ? 0 : owner;
        public string Name => Text(m, 0x30, 64);
        public float X => F(0xB0);
        public float Y => F(0xB8);
        public float Z => F(0xB4);
        public float Radius => F(0xD0);
        public byte Job => m[0x1CA];
        public int HP => Type is 1 or 2 ? I(0x1AC) : 0;
        public int MaxHP => Type is 1 or 2 ? I(0x1B0) : 0;
        public uint TargetID => Type == 1 ? U(0xDD0) : U(0x2308);
        public bool Targetable => I(0x118) == 0 && m[0x98] is 191 or 190;
        public uint U(int at) => BitConverter.ToUInt32(m, at);
        public int I(int at) => BitConverter.ToInt32(m, at);
        public float F(int at) => BitConverter.ToSingle(m, at);
    }

    static string Text(byte[] m, int at, int max)
    {
        int end = at;
        while (end < at + max && m[end] != 0)
            end++;
        return Encoding.UTF8.GetString(m, at, end - at);
    }

    C? At(IntPtr address)
    {
        if (address == IntPtr.Zero)
            return null;
        var combatant = new C { m = Read(address, CombatantSize) };
        return combatant.ID is 0 or 0xE0000000 ? null : combatant;
    }

    public List<C> All()
    {
        var result = new List<C>();
        var pointers = Read(mobArray, 8 * MobSlots);
        var seen = new HashSet<uint>();
        for (int i = 0; i < MobSlots; i++)
        {
            long address = BitConverter.ToInt64(pointers, i * 8);
            if (address == 0)
                continue;
            var combatant = At((IntPtr)address);
            if (combatant != null && seen.Add(combatant.ID))
                result.Add(combatant);
        }
        return result;
    }

    C? Self() => At(Pointer(mobArray));

    C? TargetAt(int offset) => Target == IntPtr.Zero ? null : At(Pointer(Target + offset));

    static float Distance(C a, C b)
    {
        return (float)Math.Sqrt(Math.Pow(a.X - b.X, 2) + Math.Pow(a.Y - b.Y, 2) + Math.Pow(a.Z - b.Z, 2));
    }

    static JArray Effects(C c, uint me)
    {
        var effects = new JArray();
        int count = c.Type == 1 ? 30 : 60;
        for (int i = 0; i < count; i++)
        {
            int at = 0x23B8 + i * 16;
            ushort id = BitConverter.ToUInt16(c.m, at);
            ushort stacks = BitConverter.ToUInt16(c.m, at + 2);
            float timer = BitConverter.ToSingle(c.m, at + 4);
            uint source = BitConverter.ToUInt32(c.m, at + 8);
            if (id > 0 && timer >= 0 && source > 0)
                effects.Add(new JObject { ["BuffID"] = id, ["Stack"] = stacks, ["Timer"] = timer, ["ActorID"] = source, ["isOwner"] = source == me });
        }
        return effects;
    }

    static JObject Json(C c, C? me, bool withDistance)
    {
        var m = c.m;
        string? distance = null, effectiveDistance = null;
        if (withDistance && me != null)
        {
            distance = Distance(me, c).ToString("0.00", Inv);
            effectiveDistance = (c.Radius == 0 ? m[0x96] : Distance(me, c) - c.Radius).ToString("0.00", Inv);
        }
        return new JObject
        {
            ["ID"] = c.ID,
            ["OwnerID"] = c.OwnerID,
            ["Type"] = c.Type,
            ["MonsterType"] = 0,
            ["Status"] = m[0x98],
            ["ModelStatus"] = c.I(0x118),
            ["AggressionStatus"] = 0,
            ["TargetID"] = c.TargetID,
            ["IsTargetable"] = c.Targetable,
            ["Job"] = c.Job,
            ["Name"] = c.Name,
            ["CurrentHP"] = c.HP,
            ["MaxHP"] = c.MaxHP,
            ["PosX"] = c.X,
            ["PosY"] = c.Y,
            ["PosZ"] = c.Z,
            ["Heading"] = c.F(0xC0),
            ["Radius"] = c.Radius,
            ["Distance"] = distance,
            ["EffectiveDistance"] = effectiveDistance,
            ["Effects"] = Effects(c, me?.ID ?? 0),
            ["BNpcID"] = c.U(0x84),
            ["CurrentMP"] = c.I(0x1B4),
            ["MaxMP"] = c.I(0x1B8),
            ["Level"] = m[0x1CB],
            ["BNpcNameID"] = c.U(0x2338),
            ["WorldID"] = BitConverter.ToUInt16(m, 0x2362),
            ["CurrentWorldID"] = BitConverter.ToUInt16(m, 0x2360),
            ["NPCTargetID"] = c.U(0x2308),
            ["CurrentGP"] = BitConverter.ToUInt16(m, 0x1BC),
            ["MaxGP"] = BitConverter.ToUInt16(m, 0x1BE),
            ["CurrentCP"] = BitConverter.ToUInt16(m, 0x1C0),
            ["MaxCP"] = BitConverter.ToUInt16(m, 0x1C2),
            ["PCTargetID"] = c.U(0xDD0),
            ["IsCasting1"] = m[0x2790] & 1,
            ["IsCasting2"] = m[0x2791],
            ["CastBuffID"] = c.U(0x2794),
            ["CastTargetID"] = c.U(0x27A0),
            ["CastGroundTargetX"] = c.F(0x27B0),
            ["CastGroundTargetY"] = c.F(0x27B8),
            ["CastGroundTargetZ"] = c.F(0x27B4),
            ["CastDurationCurrent"] = c.F(0x27C4),
            ["CastDurationMax"] = c.F(0x27C8),
            ["TransformationId"] = BitConverter.ToInt16(m, 0x1C4),
            ["WeaponId"] = m[0xCF0],
        };
    }

    public JObject TargetData(List<C> all)
    {
        var me = Self();
        var target = TargetAt(176);
        var targetOfTarget = target != null && target.TargetID > 0 ? all.FirstOrDefault(x => x.ID == target.TargetID) : null;
        return new JObject
        {
            ["type"] = "EnmityTargetData",
            ["Target"] = target == null ? null : Json(target, me, true),
            ["Focus"] = TargetAt(248) is { } focus ? Json(focus, me, true) : null,
            ["Hover"] = TargetAt(208) is { } hover ? Json(hover, me, true) : null,
            ["TargetOfTarget"] = targetOfTarget == null ? null : Json(targetOfTarget, me, true),
            ["Entries"] = target != null && target.Type == 2 ? EnmityEntries(all, me) : null,
        };
    }

    JArray EnmityEntries(List<C> all, C? me)
    {
        var entries = new JArray();
        if (Enmity == IntPtr.Zero)
            return entries;
        var table = Read(Enmity, 0x108);
        int count = Math.Clamp((int)BitConverter.ToInt16(table, 0x100), 0, 32);
        uint top = 0;
        for (int i = 0; i < count; i++)
            top = Math.Max(top, BitConverter.ToUInt32(table, i * 8 + 4));
        for (int i = 0; i < count; i++)
        {
            uint id = BitConverter.ToUInt32(table, i * 8);
            uint enmity = BitConverter.ToUInt32(table, i * 8 + 4);
            var c = id > 0 ? all.FirstOrDefault(x => x.ID == id) : null;
            entries.Add(new JObject
            {
                ["ID"] = id,
                ["OwnerID"] = c?.OwnerID ?? 0,
                ["Name"] = c?.Name ?? "Unknown",
                ["Enmity"] = enmity,
                ["isMe"] = me != null && id == me.ID,
                ["HateRate"] = top == 0 ? 0 : (int)((double)enmity / top * 100),
                ["Job"] = c?.Job ?? 0,
            });
        }
        return entries;
    }

    public JObject AggroList(List<C> all)
    {
        var me = Self();
        var list = new JArray();
        var currentTarget = TargetAt(176)?.ID ?? 0;
        if (Aggro != IntPtr.Zero)
        {
            var table = Read(Aggro, 0x900);
            int count = Math.Clamp((int)BitConverter.ToInt16(table, 0x8F8), 0, 31);
            for (int i = 0; i < count; i++)
            {
                uint id = BitConverter.ToUInt32(table, i * 72 + 0x38);
                uint enmity = BitConverter.ToUInt32(table, i * 72 + 0x3C);
                if (id == 0)
                    continue;
                var c = all.FirstOrDefault(x => x.ID == id);
                if (c == null)
                    continue;
                var entry = new JObject
                {
                    ["ID"] = id,
                    ["Name"] = c.Name,
                    ["HateRate"] = (int)enmity,
                    ["Order"] = i,
                    ["isCurrentTarget"] = id == currentTarget,
                    ["IsTargetable"] = c.Targetable,
                    ["CurrentHP"] = c.HP,
                    ["MaxHP"] = c.MaxHP,
                    ["Target"] = null,
                    ["Effects"] = Effects(c, me?.ID ?? 0),
                };
                if (c.TargetID > 0 && all.FirstOrDefault(x => x.ID == c.TargetID) is { } t)
                {
                    entry["Target"] = new JObject
                    {
                        ["ID"] = t.ID,
                        ["OwnerID"] = t.OwnerID,
                        ["Name"] = t.Name,
                        ["Enmity"] = 0,
                        ["isMe"] = me != null && t.ID == me.ID,
                        ["HateRate"] = 0,
                        ["Job"] = t.Job,
                    };
                }
                list.Add(entry);
            }
        }
        return new JObject { ["type"] = "EnmityAggroList", ["AggroList"] = list, ["EnmityHudList"] = HudEntries() };
    }

    JArray HudEntries()
    {
        var entries = new JArray();
        if (Hud == IntPtr.Zero)
            return entries;
        if ((DateTime.UtcNow - hudChecked).TotalSeconds > 30 || hudList == IntPtr.Zero)
        {
            hudChecked = DateTime.UtcNow;
            var address = Pointer(Hud);
            foreach (var offset in new[] { 0x30, 0x58, 0xA8, 0x20 })
            {
                if (address == IntPtr.Zero)
                    break;
                address = Pointer(address + offset);
            }
            hudList = address;
        }
        if (hudList == IntPtr.Zero)
            return entries;
        var table = Read(hudList, 16 + 8 * 24);
        int count = Math.Clamp(BitConverter.ToInt32(table, 4), 0, 8);
        for (int i = 0; i < count; i++)
        {
            int at = 16 + i * 24;
            uint hp = BitConverter.ToUInt32(table, at + 4);
            uint enmity = BitConverter.ToUInt32(table, at + 8);
            uint cast = BitConverter.ToUInt32(table, at + 12);
            entries.Add(new JObject
            {
                ["Order"] = i,
                ["ID"] = BitConverter.ToUInt32(table, at + 16),
                ["HPPercent"] = hp > 100 ? 0 : hp,
                ["EnmityPercent"] = enmity > 100 ? 0 : enmity,
                ["CastPercent"] = cast > 100 ? 0 : cast,
            });
        }
        return entries;
    }

    public JObject Targetable(List<C> all)
    {
        var enemies = new JArray();
        foreach (var c in all)
        {
            if (c.Type != 2 || !c.Targetable)
                continue;
            enemies.Add(new JObject
            {
                ["ID"] = c.ID,
                ["Name"] = c.Name,
                ["CurrentHP"] = c.HP,
                ["MaxHP"] = c.HP,
                ["IsEngaged"] = false,
                ["EffectiveDistance"] = c.m[0x96],
            });
        }
        return new JObject { ["type"] = "TargetableEnemies", ["TargetableEnemyList"] = enemies };
    }
}

class CfSettings
{
    readonly IReadMemory memory;
    readonly IntPtr settings;
    readonly IntPtr inContentFinder;
    bool first = true;

    public CfSettings(IReadMemory memory, long baseAddress, string exe)
    {
        this.memory = memory;
        var settingsHits = Sig.Rip(exe, baseAddress, "488D0D????????E8????????488BF84885C00F84????????488B4B??4889AC24", -29);
        settings = settingsHits.Count > 0 ? (IntPtr)(settingsHits[0] + 0xA8) : IntPtr.Zero;
        var flagHits = Sig.Rip(exe, baseAddress, "803D??????????74??E8????????488BC8", -15, 1);
        inContentFinder = flagHits.Count > 0 ? (IntPtr)flagHits[0] : IntPtr.Zero;
        var found = settings == IntPtr.Zero || inContentFinder == IntPtr.Zero ? "not found" : "found";
        Console.WriteLine("content finder settings memory: " + found);
    }

    public string? Line(string zoneHex, string name)
    {
        if (settings == IntPtr.Zero || inContentFinder == IntPtr.Zero)
            return null;
        var flag = new byte[1];
        memory.ReadBuffer(inContentFinder, flag, 1);
        bool active = flag[0] != 0;
        var values = new byte[5];
        if (active)
            memory.ReadBuffer(settings, values, 5);
        var id = first ? zoneHex.PadLeft(4, '0') : zoneHex;
        first = false;
        return $"{id}|{name}|{(active ? "True" : "False")}|{values[0]}|{values[1]}|{values[3]}|{values[4]}|{values[2]}";
    }
}

class GaugeMem
{
    static readonly Type ManagerType = typeof(JobGaugeMemory74).GetNestedType("JobGaugeManager", BindingFlags.Public | BindingFlags.NonPublic)!;

    static readonly Dictionary<string, string> GaugeFields = new()
    {
        ["WHM"] = "WhiteMage", ["SCH"] = "Scholar", ["AST"] = "Astrologian", ["SGE"] = "Sage", ["BRD"] = "Bard", ["MCH"] = "Machinist",
        ["DNC"] = "Dancer", ["BLM"] = "BlackMage", ["SMN"] = "Summoner", ["RDM"] = "RedMage", ["MNK"] = "Monk", ["DRG"] = "Dragoon",
        ["NIN"] = "Ninja", ["SAM"] = "Samurai", ["RPR"] = "Reaper", ["DRK"] = "DarkKnight", ["PLD"] = "Paladin", ["WAR"] = "Warrior",
        ["GNB"] = "Gunbreaker",
    };

    readonly IReadMemory memory;
    readonly IntPtr address;
    byte[]? lastRaw;
    int lastJob = -1;

    public GaugeMem(IReadMemory memory, long baseAddress, string exe)
    {
        this.memory = memory;
        var hits = Sig.Rip(exe, baseAddress, "488D0D????????0F95C2E8????????488B8D", -15);
        address = hits.Count > 0 ? (IntPtr)hits[0] : IntPtr.Zero;
        Console.WriteLine("job gauge memory: " + (address == IntPtr.Zero ? "not found" : "found"));
    }

    unsafe object? ReadManager()
    {
        if (address == IntPtr.Zero)
            return null;
        int size = Marshal.SizeOf(ManagerType);
        var buffer = new byte[size];
        memory.ReadBuffer(address, buffer, size);
        fixed (byte* p = buffer)
            return Marshal.PtrToStructure((IntPtr)p, ManagerType)!;
    }

    static byte[] RawData(object manager) => (byte[])ManagerType.GetProperty("GetRawGaugeData")!.GetValue(manager)!;

    public byte[]? ReadRaw() => ReadManager() is { } manager ? RawData(manager) : null;

    public JObject? Poll()
    {
        if (ReadManager() is not { } manager)
            return null;
        int job = (byte)ManagerType.GetField("ClassJobID")!.GetValue(manager)!;
        var raw = RawData(manager);
        if (job == lastJob && lastRaw != null && raw.AsSpan().SequenceEqual(lastRaw))
            return null;
        lastJob = job;
        lastRaw = raw;

        var jobId = (JobGaugeJob)job;
        GaugeFields.TryGetValue(jobId.ToString(), out var field);
        var gauge = new JobGaugeImpl
        {
            job = jobId,
            rawData = raw,
            baseObject = manager,
            data = field == null ? null! : (IBaseJobGauge)ManagerType.GetField(field)!.GetValue(manager)!,
        };
        var result = JObject.FromObject(gauge);
        result["type"] = "JobGaugeChanged";
        return result;
    }
}
