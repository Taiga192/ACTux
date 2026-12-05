// Job details in cactbot's format (onPlayerChangedEvent.jobDetail), from cactbot (Apache-2.0, see third_party/cactbot/LICENSE).
using System.Runtime.InteropServices;
using Cactbot;
using Newtonsoft.Json.Linq;

static class JobDetail
{
    static readonly Dictionary<int, Func<byte[], JObject>> Readers = new()
    {
        [7] = Read<JobMemory.ThaumaturgeJobMemory>,
        [19] = Read<JobMemory.PaladinJobMemory>,
        [20] = Read<JobMemory.MonkJobMemory>,
        [21] = Read<JobMemory.WarriorJobMemory>,
        [22] = Read<JobMemory.DragoonJobMemory>,
        [23] = Read<JobMemory.BardJobMemory>,
        [24] = Read<JobMemory.WhiteMageJobMemory>,
        [25] = Read<JobMemory.BlackMageJobMemory>,
        [26] = Read<JobMemory.ArcanistJobMemory>,
        [27] = Read<JobMemory.SummonerJobMemory>,
        [28] = Read<JobMemory.ScholarJobMemory>,
        [30] = Read<JobMemory.NinjaJobMemory>,
        [31] = Read<JobMemory.MachinistJobMemory>,
        [32] = Read<JobMemory.DarkKnightJobMemory>,
        [33] = Read<JobMemory.AstrologianJobMemory>,
        [34] = Read<JobMemory.SamuraiJobMemory>,
        [35] = Read<JobMemory.RedMageJobMemory>,
        [37] = Read<JobMemory.GunbreakerJobMemory>,
        [38] = Read<JobMemory.DancerJobMemory>,
        [39] = Read<JobMemory.ReaperJobMemory>,
        [40] = Read<JobMemory.SageJobMemory>,
        [41] = Read<JobMemory.ViperJobMemory>,
        [42] = Read<JobMemory.PictomancerJobMemory>,
    };

    static JObject Read<T>(byte[] raw) where T : struct
    {
        var padded = new byte[Math.Max(raw.Length, Marshal.SizeOf<T>())];
        raw.CopyTo(padded, 0);
        return JObject.FromObject(MemoryMarshal.Read<T>(padded));
    }

    public static JObject? From(int job, byte[]? raw)
    {
        if (raw == null || !Readers.TryGetValue(job, out var read))
            return null;
        return read(raw);
    }

    public static string DebugText(byte[]? raw) => raw == null ? "" : string.Join(" ", raw.Select(b => b.ToString("x2")));
}
