using System.Reflection;
using System.Runtime.InteropServices;
using Machina.FFXIV;
using Machina.FFXIV.Memory;
using Machina.FFXIV.Oodle;

static class Check
{
    static readonly Dictionary<string, string> UnscramblerToPlugin = new()
    {
        ["ActionEffect01"] = "Ability1",
        ["ActionEffect08"] = "Ability8",
        ["ActionEffect16"] = "Ability16",
        ["ActionEffect24"] = "Ability24",
        ["ActionEffect32"] = "Ability32",
        ["StatusEffectList"] = "StatusEffectList",
        ["StatusEffectList3"] = "StatusEffectList3",
        ["PlayerSpawn"] = "PlayerSpawn",
        ["NpcSpawn"] = "NpcSpawn",
        ["NpcSpawn2"] = "NpcSpawn2",
        ["ActorControl"] = "ActorControl",
        ["ActorCast"] = "ActorCast",
    };

    static bool resolversSet;

    public static void Resolvers(string root)
    {
        if (resolversSet)
            return;
        resolversSet = true;
        var library = Path.Combine(root, "native", "liboodle.so");
        NativeLibrary.SetDllImportResolver(typeof(SigScan).Assembly,
            (name, _, _) => name.StartsWith("psapi") ? NativeLibrary.Load(library) : IntPtr.Zero);
        NativeLibrary.SetDllImportResolver(typeof(N).Assembly,
            (name, _, _) => name == "oodle" ? NativeLibrary.Load(library) : IntPtr.Zero);
    }

    public static (IDictionary<string, ushort>? Table, string Why) Opcodes(string root, string version)
    {
        var managerType = typeof(FFXIVBundleDecoder).Assembly.GetTypes().First(t => t.Name == "OpcodeManager");
        var manager = managerType.GetProperty("Instance", (BindingFlags)60)!.GetValue(null);
        var setRegion = managerType.GetMethod("SetRegion", (BindingFlags)60)!;
        setRegion.Invoke(manager, new[] { Enum.Parse(setRegion.GetParameters()[0].ParameterType, "Global") });
        var current = (IDictionary<string, ushort>)managerType.GetProperty("CurrentOpcodes", (BindingFlags)60)!.GetValue(manager)!;

        if (!Unscrambler.Constants.VersionConstants.Constants.TryGetValue(version, out var constants))
            return (null, "waiting for Unscrambler: it does not know game version " + version);

        List<string> Mismatches(IDictionary<string, ushort> table)
        {
            return UnscramblerToPlugin
                .Where(k => constants.ObfuscatedOpcodes.TryGetValue(k.Key, out var expected)
                    && (!table.TryGetValue(k.Value, out var actual) || actual != expected))
                .Select(k => k.Value)
                .ToList();
        }

        var pluginMismatches = Mismatches(current);
        if (pluginMismatches.Count == 0)
            return (current, "plugin's own opcode table (verified against Unscrambler)");

        var file = Path.Combine(root, "opcodes", version + ".txt");
        if (!File.Exists(file))
            return (null, $"waiting for ravahn: {pluginMismatches.Count} opcodes do not match game version {version}");

        var table = new Dictionary<string, ushort>();
        foreach (var line in File.ReadAllLines(file))
        {
            var parts = line.Split('|');
            if (parts.Length == 2)
                table[parts[0].Trim()] = Convert.ToUInt16(parts[1].Trim(), 16);
        }
        var missing = current.Keys.Except(table.Keys).ToList();
        var fileMismatches = Mismatches(table);
        if (fileMismatches.Count == 0 && missing.Count == 0)
        {
            foreach (var entry in table)
                current[entry.Key] = entry.Value;
            return (current, "opcodes/" + version + ".txt (verified against Unscrambler; plugin's table is outdated)");
        }
        return (null, $"opcodes/{version}.txt rejected: mismatched [{string.Join(",", fileMismatches)}] missing [{string.Join(",", missing)}]");
    }

    public static string? OodleTest(string exe, out Oodle oodle)
    {
        oodle = new Oodle();
        try
        {
            oodle.Initialize(exe);
            var decoder = new OodleTCPWrapper(oodle);
            var state = new byte[oodle.OodleNetwork1TCP_State_Size()];
            var shared = new byte[oodle.OodleNetwork1_Shared_Size(17)];
            var window = new byte[0x100000];
            oodle.OodleNetwork1_Shared_SetWindow(shared, 17, window, window.Length);
            oodle.OodleNetwork1TCP_Train(state, shared, 0, 0, 0);

            for (int round = 0; round < 4; round++)
            {
                var raw = new byte[500];
                for (int i = 0; i < raw.Length; i++)
                    raw[i] = (byte)((i * i / 7 + round) & 63);
                var compressed = new byte[4096];
                oodle.OodleNetwork1TCP_Encode(state, shared, raw, raw.Length, compressed);
                var decoded = new byte[raw.Length];
                bool ok = oodle.LastLen > 0 && oodle.LastLen <= compressed.Length
                    && decoder.Decompress(compressed, 0, oodle.LastLen, decoded, raw.Length)
                    && decoded.AsSpan().SequenceEqual(raw);
                if (!ok)
                    return "Oodle round trip failed";
            }
            return null;
        }
        catch (Exception e)
        {
            var inner = e;
            while (inner.InnerException != null)
                inner = inner.InnerException;
            return "Oodle: " + inner.Message;
        }
    }

    public static int Run(string root, string exe)
    {
        Resolvers(root);
        var version = File.ReadAllText(Path.Combine(Path.GetDirectoryName(exe)!, "ffxivgame.ver")).Trim();
        Console.WriteLine("game version " + version);
        bool ready = true;

        void Report(bool passed, string message)
        {
            ready &= passed;
            Console.WriteLine((passed ? "PASS " : "FAIL ") + message);
        }

        var (table, why) = Opcodes(root, version);
        Report(table != null, "opcodes: " + why);
        var oodleError = OodleTest(exe, out _);
        Report(oodleError == null, oodleError ?? "oodle round trip");
        if (Unscrambler.Constants.VersionConstants.Constants.ContainsKey(version))
        {
            try
            {
                Unscrambler.KeyGeneratorFactory.ForGameVersion(version);
                Unscrambler.UnscramblerFactory.ForGameVersion(version);
                Report(true, "unscrambler tables load");
            }
            catch (Exception e)
            {
                Report(false, "unscrambler: " + e.Message);
            }
        }
        Console.WriteLine(ready ? "RESULT ok" : "RESULT not ready");
        return ready ? 0 : 3;
    }
}
