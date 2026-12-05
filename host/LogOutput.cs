using System.Runtime.CompilerServices;
using System.Security.Cryptography;
using System.Text;
using FFXIV_ACT_Plugin.Common;
using FFXIV_ACT_Plugin.Logfile;

class Out : ILogOutput
{
    readonly StreamWriter writer;
    readonly object sync = new();
    readonly List<(DateTime, string)> early = new();
    int sequence;

    public Action<DateTime, string>? Sink;
    public Action? OnZone;
    public Action<string, string>? AfterZone;
    public (string Id, string Name)? LastZone;
    public readonly Dictionary<string, int> Counts = new();
    public readonly Dictionary<string, long> Dmg = new();
    public DateTime First, Last;
    public int Total;

    public Out(string root)
    {
        var folder = Settings.LogFolder(root);
        Directory.CreateDirectory(folder);
        writer = new StreamWriter(Path.Combine(folder, $"Network_native_{DateTime.Now:yyyyMMdd_HHmmss}.log")) { AutoFlush = true };
        WriteLine(LogMessageType.Version, DateTime.Now, PluginVersion());
        var filter = Settings.Val("parseFilter", "party") switch
        {
            "all" => "None",
            "self" => "Self",
            "alliance" => "Alliance",
            _ => "Party",
        };
        WriteLine((LogMessageType)249, DateTime.Now,
            $"Selected Language ID: English, Disable Damage Shield: False, Disable Combine Pets: False, Parse Filter: {filter}, DoTCrits: False, RealDoTs: False");
    }

    static string PluginVersion()
    {
        try
        {
            var format = (LogFormat)RuntimeHelpers.GetUninitializedObject(typeof(LogFormat));
            return format.FormatVersion();
        }
        catch (Exception e)
        {
            Console.WriteLine("version line: " + e.Message);
            return "FFXIV_ACT_Plugin Version: " + typeof(LogFormat).Assembly.GetName().Version;
        }
    }

    public Thread ScanThread => Thread.CurrentThread;

    public List<(DateTime, string)> Early()
    {
        lock (sync)
            return early.ToList();
    }

    public void ProcessLine(int pid)
    {
        WriteLine((LogMessageType)249, DateTime.Now, $"Selected Process ID: {pid}, Dump All Network Data: False, Disable Combat Log: False, Region: Global");
    }

    string Seal(int type, string line)
    {
        if (type == 1)
        {
            sequence = 0;
            OnZone?.Invoke();
        }
        sequence++;
        var hash = SHA256.HashData(Encoding.UTF8.GetBytes(line + sequence));
        return line + Convert.ToHexString(hash).ToLowerInvariant()[..16];
    }

    void Deliver(DateTime time, string line)
    {
        writer.WriteLine(line);
        if (Sink != null)
            Sink(time, line);
        else
            early.Add((time, line));
    }

    public void WriteRaw(int type, DateTime time, string text)
    {
        text = text.Replace("\r", "").Replace("\n", "");
        lock (sync)
        {
            Total++;
            var key = "x" + type;
            Counts[key] = Counts.GetValueOrDefault(key) + 1;
            var offset = TimeZoneInfo.Local.GetUtcOffset(time);
            var sign = offset < TimeSpan.Zero ? "-" : "+";
            var line = $"{type}|{time.ToString("yyyy-MM-ddTHH:mm:ss.fffffff")}{sign}{offset:hh\\:mm}|{text}|";
            Deliver(time, Seal(type, line));
        }
    }

    public void WriteLine(LogMessageType type, DateTime time, string text)
    {
        text = text.Replace("\r", "");
        lock (sync)
        {
            Total++;
            Counts[type.ToString()] = Counts.GetValueOrDefault(type.ToString()) + 1;
            var when = time.Year < 2000 ? DateTime.Now : time;
            var line = Seal((int)type, $"{(int)type:00}|{when:O}|{text}|");
            writer.WriteLine(line);
            if ((int)type == 1)
                ReportZone(text);
            if (Sink != null)
                Sink(when, line);
            else
                early.Add((when, line));
            if ((int)type is 21 or 22)
                CountDamage(text);
        }
    }

    void ReportZone(string text)
    {
        try
        {
            var fields = text.Split('|');
            if (fields.Length > 1)
            {
                LastZone = (fields[0], fields[1]);
                AfterZone?.Invoke(fields[0], fields[1]);
            }
        }
        catch { }
    }

    void CountDamage(string text)
    {
        try
        {
            var f = text.Split('|');
            for (int i = 6; i + 1 < f.Length && i < 22; i += 2)
            {
                if (f[i].Length == 0)
                    break;
                var flags = Convert.ToUInt32(f[i], 16);
                if ((flags & 0xff) is not (3 or 5 or 6))
                    continue;
                var value = Convert.ToUInt32(f[i + 1].PadLeft(1, '0'), 16);
                long damage = value >> 16;
                if ((value & 0x4000) != 0)
                    damage |= (long)(value & 0xff) << 16;
                Dmg[f[1]] = Dmg.GetValueOrDefault(f[1]) + damage;
                var now = DateTime.Now;
                if (First == default || (now - Last).TotalSeconds > 20)
                {
                    First = now;
                    Dmg.Clear();
                    Dmg[f[1]] = damage;
                }
                Last = now;
            }
        }
        catch (Exception) { }
    }
}
