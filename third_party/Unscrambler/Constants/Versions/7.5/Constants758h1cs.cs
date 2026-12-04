namespace Unscrambler.Constants.Versions;

public static partial class GameConstants
{
    [VersionConstant]
    public static VersionConstants For758h1()
    {
        return new VersionConstants
        {
            GameVersion = "2026.11.25.0000.0000",
            TableOffsets = [0x22F9170, 0x23077F0, 0x2318ED0],
            TableSizes = [14751 * 4, 17845 * 4, 11252 * 4],
            TableRadixes = [99, 83, 116],
            TableMax = [149, 215, 97],
            MidTableOffset = 0x22F8E60,
            MidTableSize = 97 * 8,
            DayTableOffset = 0x2323EA0,
            DayTableSize = 56 * 4,
            OpcodeKeyTableSize = 215 * 4,
            OpcodeKeyTableOffset = 0x2323F80,
            ObfuscationEnabledMode = 2,
            InitZoneOpcode = 0xCA,
            UnknownObfuscationInitOpcode = 0x1B9,
            ObfuscatedOpcodes = new Dictionary<string, int>
            {
                { "PlayerSpawn", 0xD1 },
                { "NpcSpawn", 0x12C },
                { "NpcSpawn2", 0x19F },

                { "ActionEffect01", 0x34A },
                { "ActionEffect08", 0x368 },
                { "ActionEffect16", 0x2BC },
                { "ActionEffect24", 0x78 },
                { "ActionEffect32", 0x69 },

                { "StatusEffectList", 0x393 },
                { "StatusEffectList3", 0x271 },

                { "Examine", 0x8A },
                { "UpdateGearset", 0x36B },
                { "UpdateParty", 0x1EF },
                { "ActorControl", 0x175 },
                { "ActorCast", 0x324 },

                { "UnknownEffect01", 0x12D },
                { "UnknownEffect16", 0x16A },
                { "ActionEffect02", 0xE0 },
                { "ActionEffect04", 0x1AF }
            },
        };
    }
}
