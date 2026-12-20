/*
 * mod-class-tweaks (Hunter): Beast Mastery balance.
 *
 *   Spirit Bond
 *       Each health tick of Spirit Bond (on the hunter and on the pet) heals x HealMultiplier,
 *       for real players' hunters and their pets only. Same tick interval, larger ticks.
 *
 *   Invigoration
 *       When Invigoration restores mana (its 1% mana restore spell), a real player gets mana up
 *       to Invigoration.ManaPct in total, and their pet gains Invigoration.PetFocus focus.
 *
 *   Ferocious Inspiration
 *       Instead of only Arcane Shot and Steady Shot, all damage done by a real player hunter with
 *       the talent and by their pet is increased by the talent's percentage (3/6/9%). Arcane Shot
 *       and Steady Shot already get it from the talent itself and are left alone, so every attack
 *       gets the bonus exactly once. The 3% party and raid aura is unchanged.
 *
 *   Cobra Strikes
 *       Proc chance per rank set from the conf (stock 20/40/60%). The core copies the chance into
 *       its proc data when it loads, so it is changed there, once at startup: a restart is needed
 *       for new values, and it applies to every hunter, playerbots included.
 *
 * Talent rank spells are read from Talent.dbc at startup (first rank IDs below), and Spirit
 * Bond's pet auras from spell_pet_auras, so no rank or aura IDs beyond the first are hardcoded.
 */

#include "ClassTweaks.h"
#include "DBCStores.h"
#include "Log.h"
#include "Pet.h"
#include "Spell.h"
#include "SpellInfo.h"
#include "SpellMgr.h"
#include <unordered_set>
#include <vector>

namespace
{
    using namespace ClassTweaks;

    constexpr uint32 SPELL_SPIRIT_BOND_RANK_1 = 19578;
    constexpr uint32 SPELL_FEROCIOUS_INSPIRATION_RANK_1 = 34455;
    constexpr uint32 SPELL_COBRA_STRIKES_RANK_1 = 53256;
    constexpr uint32 SPELL_INVIGORATION_MANA = 53398;  // the mana restore Invigoration casts

    // Spirit Bond: the talent ranks, anything they trigger, and the auras they put on the pet.
    std::unordered_set<uint32> spiritBondSpells;

    // Ferocious Inspiration ranks, highest first: talent spell, percentage, and the spells its
    // own modifier already covers (Arcane Shot, Steady Shot).
    struct FerociousInspirationRank
    {
        uint32 talent;
        int32 pct;
        flag96 classMask;
    };
    std::vector<FerociousInspirationRank> ferociousInspirationRanks;

    // Stock mana restore of Invigoration, in percent.
    int32 invigorationStockPct = 1;

    // The talent's rank spells, from Talent.dbc, lowest first.
    std::vector<uint32> TalentRanks(uint32 firstRank)
    {
        std::vector<uint32> ranks;
        for (uint32 i = 0; i < sTalentStore.GetNumRows(); ++i)
        {
            TalentEntry const* talent = sTalentStore.LookupEntry(i);
            if (!talent || talent->RankID[0] != firstRank)
                continue;

            for (uint32 rank : talent->RankID)
                if (rank)
                    ranks.push_back(rank);
            break;
        }
        return ranks;
    }

    // The real player hunter behind this attacker (the hunter, or a hunter pet's owner).
    Player* HunterOf(Unit* attacker)
    {
        Player* hunter = attacker->ToPlayer();
        if (!hunter && attacker->IsHunterPet())
            if (Unit* owner = attacker->GetOwner())
                hunter = owner->ToPlayer();

        if (!hunter || hunter->getClass() != CLASS_HUNTER || !IsRealPlayer(hunter))
            return nullptr;
        return hunter;
    }

    FerociousInspirationRank const* FerociousInspiration(Player* hunter)
    {
        for (FerociousInspirationRank const& rank : ferociousInspirationRanks)
            if (hunter->HasTalent(rank.talent, hunter->GetActiveSpec()))
                return &rank;
        return nullptr;
    }

    // The Ferocious Inspiration percentage for this damage, or 0.
    int32 FerociousInspirationPct(Unit* attacker, SpellInfo const* spellInfo)
    {
        if (!config.ferociousInspirationAllDamage || !attacker || ferociousInspirationRanks.empty())
            return 0;

        Player* hunter = HunterOf(attacker);
        if (!hunter)
            return 0;

        FerociousInspirationRank const* rank = FerociousInspiration(hunter);
        if (!rank)
            return 0;

        // The hunter's Arcane Shot and Steady Shot already have it from the talent.
        if (spellInfo && attacker == hunter && spellInfo->IsAffected(SPELLFAMILY_HUNTER, rank->classMask))
            return 0;

        return rank->pct;
    }
}

namespace ClassTweaks
{
    // Runs once at startup, before the world runs.
    void HunterBalanceOnStartup()
    {
        // Spirit Bond
        spiritBondSpells.clear();
        for (uint32 rank : TalentRanks(SPELL_SPIRIT_BOND_RANK_1))
        {
            spiritBondSpells.insert(rank);
            SpellInfo const* info = sSpellMgr->GetSpellInfo(rank);
            for (uint8 i = 0; info && i < MAX_SPELL_EFFECTS; ++i)
            {
                if (info->Effects[i].TriggerSpell)
                    spiritBondSpells.insert(info->Effects[i].TriggerSpell);
                if (PetAura const* petAura = sSpellMgr->GetPetAura(rank, i))
                    if (uint32 aura = petAura->GetAura(0))
                        spiritBondSpells.insert(aura);
            }
        }

        // Ferocious Inspiration
        ferociousInspirationRanks.clear();
        for (uint32 rank : TalentRanks(SPELL_FEROCIOUS_INSPIRATION_RANK_1))
        {
            SpellInfo const* info = sSpellMgr->GetSpellInfo(rank);
            for (uint8 i = 0; info && i < MAX_SPELL_EFFECTS; ++i)
                if (info->Effects[i].ApplyAuraName == SPELL_AURA_ADD_PCT_MODIFIER)
                    ferociousInspirationRanks.insert(ferociousInspirationRanks.begin(),
                        { rank, info->Effects[i].CalcValue(), info->Effects[i].SpellClassMask });
        }

        // Invigoration: the stock mana restore percentage
        if (SpellInfo const* info = sSpellMgr->GetSpellInfo(SPELL_INVIGORATION_MANA))
            for (uint8 i = 0; i < MAX_SPELL_EFFECTS; ++i)
                if (info->Effects[i].Effect == SPELL_EFFECT_ENERGIZE_PCT)
                    invigorationStockPct = info->Effects[i].CalcValue();

        // Cobra Strikes: proc chance per rank
        std::vector<uint32> cobraRanks = TalentRanks(SPELL_COBRA_STRIKES_RANK_1);
        uint32 cobraChanged = 0;
        for (size_t i = 0; i < cobraRanks.size() && i < 3; ++i)
        {
            uint32 chance = config.cobraStrikesChance[i];
            if (!chance)
                continue;

            if (SpellProcEntry const* proc = sSpellMgr->GetSpellProcEntry(cobraRanks[i]))
            {
                const_cast<SpellProcEntry*>(proc)->Chance = float(std::min<uint32>(chance, 100));
                ++cobraChanged;
            }
        }

        LOG_INFO("module", "mod-class-tweaks: Hunter tweaks ready (Spirit Bond {} spells, Ferocious Inspiration {} ranks, "
            "Invigoration stock {}%, Cobra Strikes {} of {} ranks changed).",
            spiritBondSpells.size(), ferociousInspirationRanks.size(), invigorationStockPct, cobraChanged, cobraRanks.size());
    }

    // Spirit Bond health ticks (only periodic heals carry its spells).
    void HunterOnHeal(Unit* target, uint32& heal, SpellInfo const* spellInfo)
    {
        if (config.spiritBondHealMultiplier == 1.0f || !heal || !target || !spiritBondSpells.count(spellInfo->Id))
            return;

        // The hunter, or the pet: either way the owner decides.
        Player* hunter = target->ToPlayer();
        if (!hunter)
            if (Unit* owner = target->GetOwner())
                hunter = owner->ToPlayer();

        if (!hunter || hunter->getClass() != CLASS_HUNTER || !IsRealPlayer(hunter))
            return;

        heal = uint32(heal * config.spiritBondHealMultiplier);
    }

    // After a spell's effects. Only real player hunters get here.
    void HunterOnSpellCast(Player* hunter, SpellInfo const* spellInfo)
    {
        if (spellInfo->Id != SPELL_INVIGORATION_MANA)
            return;

        if (config.invigorationManaPct > uint32(invigorationStockPct))
        {
            uint32 extra = hunter->GetMaxPower(POWER_MANA) * (config.invigorationManaPct - invigorationStockPct) / 100;
            if (extra)
                hunter->EnergizeBySpell(hunter, SPELL_INVIGORATION_MANA, extra, POWER_MANA);
        }

        if (config.invigorationPetFocus)
            if (Pet* pet = hunter->GetPet())
                if (pet->IsAlive() && pet->getPowerType() == POWER_FOCUS)
                    pet->EnergizeBySpell(pet, SPELL_INVIGORATION_MANA, config.invigorationPetFocus, POWER_FOCUS);
    }

    void HunterOnSpellDamage(Unit* attacker, int32& damage, SpellInfo const* spellInfo)
    {
        if (damage <= 0)
            return;

        if (int32 pct = FerociousInspirationPct(attacker, spellInfo))
            AddPct(damage, pct);
    }

    void HunterOnPeriodicDamage(Unit* attacker, uint32& damage, SpellInfo const* spellInfo)
    {
        if (!damage)
            return;

        if (int32 pct = FerociousInspirationPct(attacker, spellInfo))
            damage = uint32(damage * (100.0f + pct) / 100.0f);
    }

    // Auto attacks (the pet's melee, the hunter's melee).
    void HunterOnMeleeDamage(Unit* attacker, uint32& damage)
    {
        if (!damage)
            return;

        if (int32 pct = FerociousInspirationPct(attacker, nullptr))
            damage = uint32(damage * (100.0f + pct) / 100.0f);
    }
}
