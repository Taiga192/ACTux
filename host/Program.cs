using System.Diagnostics;
using System.Globalization;
using System.Reflection;
using System.Runtime.InteropServices;
using FFXIV_ACT_Plugin.Common;
using FFXIV_ACT_Plugin.Config;
using FFXIV_ACT_Plugin.Logfile;
using FFXIV_ACT_Plugin.Memory;
using FFXIV_ACT_Plugin.Memory.MemoryProcessors;
using FFXIV_ACT_Plugin.Memory.MemoryReader;

var root = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "..", ".."));
Settings.Init(root);
var kernel32 = Path.Combine(root, "native", "libk32.so");
NativeLibrary.SetDllImportResolver(typeof(ProcessManager).Assembly,
    (name, _, _) => name.StartsWith("kernel32") ? NativeLibrary.Load(kernel32) : IntPtr.Zero);

string? Arg(string mode, int offset = 1)
{
    int i = Array.IndexOf(args, mode);
    return i >= 0 && i + offset < args.Length ? args[i + offset] : null;
}

if (Arg("check") is { } checkExe)
    return Check.Run(root, checkExe);
if (Array.IndexOf(args, "simulate") >= 0)
    return Simulate.Run(root, Arg("simulate", 1)!, Arg("simulate", 2)!, Arg("simulate", 3)!, double.Parse(Arg("simulate", 4)!, CultureInfo.InvariantCulture));
if (Arg("parsefile") is { } parseLog)
    return ParseFile.Run(parseLog);
if (Arg("encounters") is { } encounterLog)
    return ParseFile.Encounters(encounterLog);

var replay = Arg("replay");
var game = Game.Find() ?? (replay != null ? Game.Offline(root) : null);
if (game == null)
{
    Console.WriteLine("ffxiv_dx11.exe not running");
    return 1;
}
Console.WriteLine($"game pid {game.Pid} base 0x{game.Base:x} size 0x{game.Size:x} version {game.Version}");

var di = new Mini();
var processes = new Procs(game);
di.Put(typeof(IProcessManager), processes);
di.Put(typeof(IServiceProvider), di);
var settings = (ISettingsMediator)di.GetService(typeof(ISettingsMediator))!;
settings.DataCollectionSettings = new DataCollectionSettingsEventArgs();
settings.ParseSettings = new ParseSettings();
settings.ProcessException = (_, message) => Console.WriteLine("plugin: " + message);
var language = Plugin.SetMember(settings.ParseSettings, "LanguageID", "English");
Console.WriteLine($"language ({language.GetType().Name}) = {language}");

foreach (var list in Plugin.ResourceLists())
{
    var load = list.GetMethod("LoadResources")!;
    Try("load " + list.Name, () =>
    {
        load.Invoke(di.GetService(list)!, Plugin.EnglishArguments(load));
        return "(" + string.Join(",", load.GetParameters().Select(p => p.ParameterType.Name + " " + p.Name)) + ")";
    });
}

var output = new Out(root);
di.Put(typeof(ILogOutput), output);
di.Put(typeof(IActWrapper), new EngineWrap(new Engine()));
di.Put(typeof(IBenchmarkRepository), new Bench());
Try("settings", () => di.GetService(typeof(DataEvent)));
var signatures = (ISignatureManager?)Try("construct SignatureManager", () => Get<ISignatureManager>());
foreach (var type in new[] { typeof(DataEventProcessor), typeof(IMobArrayProcessor), typeof(ICombatantManager), typeof(IPartyProcessor), typeof(ILogProcessor) })
    Try("build " + type.Name, () => di.GetService(type));

var scan = Stopwatch.StartNew();
processes.Fire();
Console.WriteLine($"process scan took {scan.ElapsedMilliseconds} ms");

Try("signature validation", () =>
{
    var problems = signatures!.ValidateWithMessage();
    return string.IsNullOrEmpty(problems) ? "all found" : problems;
});
foreach (SignatureType type in Enum.GetValues(typeof(SignatureType)))
    Try("  sig " + type, () => "0x" + signatures!.Read(type).ToString("x"));
Try("zone", () =>
{
    var zone = Get<IZoneMapProcessor>();
    zone.Refresh();
    return $"territory {zone.ZoneID} map {zone.MapID}";
});
Try("server time", () =>
{
    var time = Get<IServerTimeProcessor>();
    time.Refresh();
    return time.ServerTime;
});
Try("player", () =>
{
    var player = Get<IPlayerProcessor>();
    player.Refresh();
    return Describe(player.Player);
});
Try("raw mob pointers", () =>
{
    var buffer = new byte[8 * 600];
    Get<IReadMemory>().ReadBuffer(signatures!.Read(SignatureType.MobArray), buffer, buffer.Length);
    var pointers = Enumerable.Range(0, 600).Select(i => BitConverter.ToInt64(buffer, i * 8)).ToArray();
    return pointers.Count(x => x != 0) + " nonzero, first " + string.Join(" ", pointers.Take(6).Select(x => x.ToString("x")));
});
Try("mob array", () =>
{
    var mobs = Get<IMobArrayProcessor>();
    mobs.Refresh();
    return mobs.MobArray.Count(x => x != IntPtr.Zero) + " entries";
});
Try("combatants", () =>
{
    var manager = Get<ICombatantManager>();
    for (int i = 0; i < 5; i++)
    {
        manager.Rescan();
        manager.Refresh();
        Thread.Sleep(150);
    }
    var list = manager.Combatants.Where(x => x != null && x.ID != 0).ToList();
    var shown = list.Take(12).Select(x =>
        $"       {(x.Name?.Length > 0 ? x.Name[..1] + "***" : "-")} id {x.ID:X} job {x.Job} lv {x.Level} hp {x.CurrentHP}/{x.MaxHP}");
    return list.Count + " total\n" + string.Join("\n", shown);
});

if (replay != null)
    Live.Replay = replay;
if (args.Contains("live") || replay != null)
    return Live.Run(di, settings, game, root);
return 0;

T Get<T>() => (T)di.GetService(typeof(T))!;

object? Try(string what, Func<object?> action)
{
    try
    {
        var result = action();
        Console.WriteLine($"[ok]   {what}: {result}");
        return result;
    }
    catch (Exception e)
    {
        var inner = e;
        while (inner.InnerException != null)
            inner = inner.InnerException;
        var stack = string.Join("\n", (inner.StackTrace ?? "").Split('\n').Take(4));
        Console.WriteLine($"[FAIL] {what}: {inner.GetType().Name} {inner.Message}\n{stack}");
        return null;
    }
}

static string Describe(object? value)
{
    if (value == null)
        return "null";
    return string.Join(" ", value.GetType().GetProperties().Take(9).Select(p => p.Name + "=" + p.GetValue(value)));
}

class Game
{
    public int Pid;
    public long Base;
    public int Size;
    public string Version = "";
    public string File = "";

    static string ReadVersion(string exe)
    {
        return System.IO.File.ReadAllText(Path.Combine(Path.GetDirectoryName(exe)!, "ffxivgame.ver")).Trim();
    }

    public static Game? Offline(string root)
    {
        var dir = Environment.GetEnvironmentVariable("FFXIV_EXE") is { } exePath
            ? Path.GetDirectoryName(exePath)!
            : System.IO.File.ReadAllText(Path.Combine(root, "state", "gamedir.txt")).Trim();
        var exe = Path.Combine(dir, "ffxiv_dx11.exe");
        if (!System.IO.File.Exists(exe))
            return null;
        return new Game { Pid = Environment.ProcessId, File = exe, Version = ReadVersion(exe) };
    }

    public static Game? Find()
    {
        foreach (var dir in Directory.GetDirectories("/proc"))
        {
            if (!int.TryParse(Path.GetFileName(dir), out var pid))
                continue;
            try
            {
                if (!System.IO.File.ReadAllText(dir + "/comm").StartsWith("ffxiv_dx11"))
                    continue;
                foreach (var line in System.IO.File.ReadLines(dir + "/maps"))
                {
                    var parts = line.Split(' ', 6, StringSplitOptions.RemoveEmptyEntries);
                    if (parts.Length < 6 || !parts[5].EndsWith("/ffxiv_dx11.exe") || parts[1][3] != 'p' || parts[2].Trim('0') != "")
                        continue;
                    var baseAddress = Convert.ToInt64(parts[0].Split('-')[0], 16);
                    using var exe = System.IO.File.OpenRead(parts[5]);
                    var header = new byte[4096];
                    exe.ReadExactly(header);
                    var pe = BitConverter.ToInt32(header, 60);
                    return new Game
                    {
                        Pid = pid,
                        Base = baseAddress,
                        Size = BitConverter.ToInt32(header, pe + 80),
                        File = parts[5],
                        Version = ReadVersion(parts[5]),
                    };
                }
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }
        return null;
    }
}

class Procs : IProcessManager
{
    public Procs(Game game)
    {
        Current = new CurrentProcess
        {
            Handle = (IntPtr)game.Pid,
            ProcessId = game.Pid,
            BaseAddress = (IntPtr)game.Base,
            MaxModuleSize = game.Size,
            IsAdministrator = true,
            Process = Process.GetProcessById(game.Pid),
            GameVersion = game.Version,
            GameFile = game.File,
            ClientMode = Enum.GetValues<FFXIVClientMode>().First(x => x.ToString().Contains("64")),
        };
        Console.WriteLine("client modes: " + string.Join(",", Enum.GetNames<FFXIVClientMode>()) + " -> " + Current.ClientMode);
    }

    public CurrentProcess Current { get; }
    public event EventHandler? ProcessChanged;
    public bool Verify() => true;
    public void Dispose() { }
    public void Fire() => ProcessChanged?.Invoke(this, EventArgs.Empty);
}

class Mini : IServiceProvider
{
    static readonly Type[] Anchors =
    {
        typeof(ProcessManager), typeof(ISettingsMediator), typeof(LogFormat), typeof(FFXIV_ACT_Plugin.Resource.IActionList),
        typeof(FFXIV_ACT_Plugin.Network.IScanPackets), typeof(IDataRepository), typeof(FFXIV_ACT_Plugin.Parse.ParseMediator),
    };

    readonly Dictionary<Type, object> instances = new();
    readonly Type[] types = Anchors.SelectMany(LoadableTypes).ToArray();

    static Type[] LoadableTypes(Type anchor)
    {
        try
        {
            return anchor.Assembly.GetTypes();
        }
        catch (ReflectionTypeLoadException e)
        {
            return e.Types.Where(x => x != null).ToArray()!;
        }
    }

    public void Put(Type type, object instance) => instances[type] = instance;

    public object? GetService(Type type)
    {
        if (instances.TryGetValue(type, out var existing))
            return existing;
        var implementation = type;
        if (type.IsInterface || type.IsAbstract)
        {
            implementation = types.FirstOrDefault(x => x.IsClass && !x.IsAbstract && type.IsAssignableFrom(x))
                ?? throw new Exception("no impl for " + type);
        }
        if (instances.TryGetValue(implementation, out existing))
            return instances[type] = existing;
        if (type.IsGenericType || implementation.IsPrimitive)
            throw new Exception("cannot build " + type);

        var constructor = implementation.GetConstructors().OrderByDescending(x => x.GetParameters().Length).First();
        object Create() => constructor.Invoke(constructor.GetParameters().Select(p => GetService(p.ParameterType)).ToArray());

        bool perUse = implementation.Namespace == "FFXIV_ACT_Plugin.Parse" && implementation.Name.EndsWith("State");
        if (perUse)
            return Create();
        var instance = Create();
        instances[implementation] = instance;
        instances[type] = instance;
        return instance;
    }
}
