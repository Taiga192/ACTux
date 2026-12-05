using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.Threading;

namespace Triggers
{
    public enum PartyType
    {
        None = 0,
        Party = 1,
        Alliance = 2,
    }

    public delegate void ZoneChangedDelegate(uint zoneId, string zoneName);

    public class Combatant
    {
        public uint ID { get; set; }
        public uint OwnerID { get; set; }
        public byte type { get; set; }
        public int Job { get; set; }
        public int Level { get; set; }
        public string Name { get; set; }
        public uint CurrentHP { get; set; }
        public uint MaxHP { get; set; }
        public uint CurrentMP { get; set; }
        public uint MaxMP { get; set; }
        public uint CurrentCP { get; set; }
        public uint MaxCP { get; set; }
        public uint CurrentGP { get; set; }
        public uint MaxGP { get; set; }
        public bool IsCasting { get; set; }
        public uint CastBuffID { get; set; }
        public uint CastTargetID { get; set; }
        public float CastDurationCurrent { get; set; }
        public float CastDurationMax { get; set; }
        public float PosX { get; set; }
        public float PosY { get; set; }
        public float PosZ { get; set; }
        public float Heading { get; set; }
        public uint CurrentWorldID { get; set; }
        public uint WorldID { get; set; }
        public string WorldName { get; set; }
        public uint BNpcNameID { get; set; }
        public uint BNpcID { get; set; }
        public uint TargetID { get; set; }
        public byte EffectiveDistance { get; set; }
        public PartyType PartyType { get; set; }
        public IntPtr Address { get; set; }
        public int Order { get; set; }

        public static Combatant From(Dictionary<string, object> json)
        {
            return new Combatant
            {
                ID = (uint)json.Number("ID"),
                OwnerID = (uint)json.Number("OwnerID"),
                type = (byte)json.Number("Type"),
                Job = (int)json.Number("Job"),
                Level = (int)json.Number("Level"),
                Name = json.Text("Name") ?? "",
                CurrentHP = (uint)json.Number("CurrentHP"),
                MaxHP = (uint)json.Number("MaxHP"),
                CurrentMP = (uint)json.Number("CurrentMP"),
                MaxMP = (uint)json.Number("MaxMP"),
                CurrentCP = (uint)json.Number("CurrentCP"),
                MaxCP = (uint)json.Number("MaxCP"),
                CurrentGP = (uint)json.Number("CurrentGP"),
                MaxGP = (uint)json.Number("MaxGP"),
                IsCasting = json.Number("IsCasting1") != 0,
                CastBuffID = (uint)json.Number("CastBuffID"),
                CastTargetID = (uint)json.Number("CastTargetID"),
                CastDurationCurrent = (float)json.Number("CastDurationCurrent"),
                CastDurationMax = (float)json.Number("CastDurationMax"),
                PosX = (float)json.Number("PosX"),
                PosY = (float)json.Number("PosY"),
                PosZ = (float)json.Number("PosZ"),
                Heading = (float)json.Number("Heading"),
                CurrentWorldID = (uint)json.Number("CurrentWorldID"),
                WorldID = (uint)json.Number("WorldID"),
                WorldName = json.Text("WorldName") ?? "",
                BNpcNameID = (uint)json.Number("BNpcNameID"),
                BNpcID = (uint)json.Number("BNpcID"),
                TargetID = (uint)json.Number("TargetID"),
                EffectiveDistance = (byte)json.Number("EffectiveDistance"),
                PartyType = (PartyType)(int)json.Number("PartyType"),
            };
        }
    }

    public class GameData
    {
        readonly GamePlugin plugin;

        public GameData(GamePlugin plugin)
        {
            this.plugin = plugin;
        }

        public uint GetCurrentPlayerID()
        {
            return plugin.PlayerId;
        }

        public List<Combatant> GetCombatantList()
        {
            return plugin.Combatants;
        }

        public Process GetCurrentFFXIVProcess()
        {
            return null;
        }
    }

    public class GameEvents
    {
        public event ZoneChangedDelegate ZoneChanged;

        public void RaiseZoneChanged(uint zoneId, string zoneName)
        {
            ZoneChanged?.Invoke(zoneId, zoneName);
        }
    }

    public class GamePlugin
    {
        readonly Overlay overlay;

        public GameData DataRepository { get; }
        public GameEvents DataSubscription { get; } = new GameEvents();

        internal uint PlayerId;
        internal List<Combatant> Combatants = new List<Combatant>();

        public GamePlugin(Overlay overlay)
        {
            this.overlay = overlay;
            DataRepository = new GameData(this);
        }

        public void Start()
        {
            new Thread(Poll) { IsBackground = true, Name = "combatants" }.Start();
        }

        public void PrimaryPlayer(Dictionary<string, object> message)
        {
            PlayerId = (uint)message.Number("charID");
        }

        void Poll()
        {
            while (true)
            {
                Thread.Sleep(500);
                if (!overlay.IsConnected)
                    continue;
                var reply = overlay.Call(new Dictionary<string, object> { ["call"] = "getCombatants" }, 2000);
                var list = reply?.List("combatants");
                if (list == null)
                    continue;
                var combatants = new List<Combatant>(list.Count);
                foreach (var item in list)
                {
                    if (item is Dictionary<string, object> json)
                        combatants.Add(Combatant.From(json));
                }
                Combatants = combatants;
            }
        }
    }

    static class ActLine
    {
        static readonly Dictionary<int, string> Names = new Dictionary<int, string>
        {
            [0] = "ChatLog",
            [1] = "Territory",
            [2] = "ChangePrimaryPlayer",
            [3] = "AddCombatant",
            [4] = "RemoveCombatant",
            [11] = "PartyList",
            [12] = "PlayerStats",
            [20] = "StartsCasting",
            [21] = "ActionEffect",
            [22] = "AOEActionEffect",
            [23] = "CancelAction",
            [24] = "DoTHoT",
            [25] = "Death",
            [26] = "StatusAdd",
            [27] = "TargetIcon",
            [28] = "WaymarkMarker",
            [29] = "SignMarker",
            [30] = "StatusRemove",
            [31] = "Gauge",
            [32] = "World",
            [33] = "Director",
            [34] = "NameToggle",
            [35] = "Tether",
            [36] = "LimitBreak",
            [37] = "EffectResult",
            [38] = "StatusList",
            [39] = "UpdateHp",
            [40] = "ChangeMap",
            [41] = "SystemLogMessage",
            [42] = "StatusList3",
            [43] = "StatusListForay3",
            [249] = "Settings",
            [250] = "Process",
            [251] = "Debug",
            [252] = "PacketDump",
            [253] = "Version",
            [254] = "Error",
        };

        public static string From(IList<string> fields)
        {
            if (fields.Count < 3 || !int.TryParse(fields[0], NumberStyles.None, CultureInfo.InvariantCulture, out var type))
                return null;
            if (!DateTimeOffset.TryParse(fields[1], CultureInfo.InvariantCulture, DateTimeStyles.None, out var time))
                return null;
            var name = Names.TryGetValue(type, out var known) ? known : type.ToString(CultureInfo.InvariantCulture);
            var body = new string[fields.Count - 3];
            for (var i = 0; i < body.Length; i++)
                body[i] = fields[i + 2];
            return $"[{time.LocalDateTime:HH:mm:ss.fff}] {name} {type:X2}:{string.Join(":", body)}";
        }
    }
}
