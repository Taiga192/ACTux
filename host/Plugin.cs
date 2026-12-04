using System.Reflection;
using System.Text.RegularExpressions;
using FFXIV_ACT_Plugin.Common;
using FFXIV_ACT_Plugin.Config;
using FFXIV_ACT_Plugin.Parse;

class Wrap : IActWrapper
{
    public string CharName { get; set; } = "";
    public int TimeStampLen { get; set; }
    public bool LogPathHasCharName { get; set; }
    public Regex ZoneChangeRegex { get; set; } = new("a^");
    public string LogFilePath { get; set; } = "";
    public string LogFileFilter { get; set; } = "";
    public int GlobalTimeSorter { get; set; }
    public bool InCombat => false;
    public long NoDamage => -1;
    public long Miss => -2;
    public long Death => -3;

    public bool IsMainFormVisible() => true;
    public void OpenLog(bool a, bool b) { }
    public bool SetEncounter(DateTime time, string attacker, string victim) => true;
    public virtual void AddCombatAction(int swingType, bool critical, string special, long damage, DateTime time, int sort,
        string ability, string attacker, string damageType, string victim, Dictionary<string, object> tags) { }
    public void ChangeZone(string zone) { }
    public void ActCommands(string command) { }
    public void EndCombat(bool export) { }

    public void WriteErrorLog(Exception e, string message)
    {
        Console.WriteLine("plugin error: " + message + " " + e.Message);
    }
}

class Bench : IBenchmarkRepository
{
    public void Measure(string name, Action action) => action();
    public T Measure<T>(string name, Func<T> action) => action();
    public BenchmarkStats GetBenchmarkStats(string name) => default!;
    public BenchmarkStats[] GetAllBenchmarkStats() => Array.Empty<BenchmarkStats>();
    public void ResetBenchmarkStats(string name) { }
}

static class Plugin
{
    public static Type MemberType(Type owner, string name)
    {
        return owner.GetField(name)?.FieldType ?? owner.GetProperty(name)?.PropertyType
            ?? throw new MissingMemberException(owner.Name, name);
    }

    public static object SetMember(object target, string name, string enumValue)
    {
        var type = MemberType(target.GetType(), name);
        object value = type.IsEnum ? Enum.Parse(type, enumValue) : Convert.ChangeType(1, type);
        target.GetType().GetField(name)?.SetValue(target, value);
        target.GetType().GetProperty(name)?.SetValue(target, value);
        return value;
    }

    public static IEnumerable<Type> ResourceLists()
    {
        return typeof(FFXIV_ACT_Plugin.Resource.IActionList).Assembly.GetTypes()
            .Where(x => x.IsInterface && x.GetMethod("LoadResources") != null);
    }

    public static object?[] EnglishArguments(MethodInfo method)
    {
        return method.GetParameters().Select(p =>
        {
            var type = p.ParameterType;
            if (type.IsEnum)
                return Enum.GetNames(type).Contains("English") ? Enum.Parse(type, "English") : Enum.ToObject(type, 1);
            if (type == typeof(int))
                return 1;
            if (type == typeof(bool))
                return (object)false;
            return null;
        }).ToArray();
    }

    public static ParseMediator BuildParser(Mini di, bool loadResources = true)
    {
        if (loadResources)
        {
            foreach (var list in ResourceLists())
                list.GetMethod("LoadResources")!.Invoke(di.GetService(list), null);
        }
        return (ParseMediator)di.GetService(typeof(ParseMediator))!;
    }

    public static ISettingsMediator OfflineSettings(Mini di)
    {
        var settings = (ISettingsMediator)di.GetService(typeof(ISettingsMediator))!;
        settings.DataCollectionSettings = new DataCollectionSettingsEventArgs();
        SetMember(settings.DataCollectionSettings, "RegionID", "Global");
        settings.ParseSettings = new ParseSettings();
        settings.ProcessException = (_, message) => Console.WriteLine("plugin: " + message);
        SetMember(settings.ParseSettings, "LanguageID", "English");
        return settings;
    }
}
