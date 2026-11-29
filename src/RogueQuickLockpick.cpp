/*
 * mod-class-tweaks (Rogue): open a lockbox in one step.
 *
 * Based on buildthehomelab/wow-mod-quick-lockpick (MIT):
 *
 *   right-click a locked box  Pick Lock is cast on it, with every normal check (cast time,
 *                             moving interrupts it, skill too low or an orange lock's "Try
 *                             again" fails with the usual message)
 *   the box comes unlocked    it opens, as a second right-click would
 *
 * The client grays an item out when it sends CMSG_OPEN_ITEM and gives it back on the loot window
 * or on an item error for it. A right-click pick that fails or is interrupted sends the core's
 * own "Item is locked" error for the box (what its handler sends for a locked box), so the box
 * can be right-clicked again.
 *
 * The client didn't start this Pick Lock itself, and a cast failure for it (SMSG_CAST_FAILED,
 * cast count 0) arriving while the client is waiting on the box crashes the client. While a
 * right-click pick is pending, that one packet is held back; the reason is shown as on-screen
 * text instead. So a failed or interrupted pick only sends packets the core's own handlers send
 * for a locked box. (The original also used SMSG_LOOT_RELEASE_RESPONSE to give the box back,
 * which the client doesn't honour without a loot window; that is gone too.)
 *
 * Changes from the original: the item error above, playerbots are excluded through the shared
 * check (which fails the build instead of silently including bots if the core renames it), the
 * all-spells hook rejects non-players before looking at spell effects, and the state lives in
 * the module's single per-player DataMap entry.
 */

#include "ClassTweaks.h"
#include "DBCStores.h"
#include "Item.h"
#include "ScriptMgr.h"
#include "Spell.h"
#include "SpellInfo.h"
#include "SpellMgr.h"
#include "WorldPacket.h"

namespace
{
    using namespace ClassTweaks;

    constexpr uint32 SPELL_PICK_LOCK = 1804;

    // Backpack and bags, not the bank.
    bool IsInBags(Item const* item)
    {
        return Player::IsInventoryPos(item->GetBagSlot(), item->GetSlot());
    }

    // A box with loot that's still locked. Wrapped gifts and other openable items don't count.
    bool IsLockedBox(Item const* item)
    {
        ItemTemplate const* proto = item->GetTemplate();
        return proto && proto->LockID && proto->HasFlag(ITEM_FLAG_HAS_LOOT) && !item->IsWrapped() && item->IsLocked();
    }

    // Whether Pick Lock is one of the ways to open this lock. Boxes that need a key keep the
    // stock "Item is locked".
    bool IsPickable(uint32 lockId)
    {
        LockEntry const* lock = sLockStore.LookupEntry(lockId);
        if (!lock)
            return false;

        for (uint8 i = 0; i < MAX_LOCK_CASE; ++i)
            if (lock->Type[i] == LOCK_KEY_SKILL && lock->Index[i] == LOCKTYPE_PICKLOCK)
                return true;

        return false;
    }

    // What the core's CMSG_OPEN_ITEM handler does with an unlocked box. Other modules'
    // OnPlayerBeforeOpenItem hooks get their say.
    bool OpenBox(Player* player, Item* item)
    {
        if (!player->IsAlive() || !sScriptMgr->OnPlayerBeforeOpenItem(player, item))
            return false;

        player->SendLoot(item->GetGUID(), LOOT_CORPSE);
        return true;
    }

    // The box an open-lock cast is aimed at, if it's in the caster's own bags. Looked up again by
    // GUID: the spell's raw item pointer can outlive an item destroyed mid-cast. A box someone
    // else put in the trade window isn't found in the caster's inventory and is skipped.
    Item* OwnBoxTarget(Spell* spell, Player* player)
    {
        if (!(spell->m_targets.GetTargetMask() & TARGET_FLAG_ITEM))
            return nullptr;

        Item* item = player->GetItemByGuid(spell->m_targets.GetItemTargetGUID());
        if (!item || item->IsInTrade() || !IsInBags(item))
            return nullptr;

        ItemTemplate const* proto = item->GetTemplate();
        if (!proto || !proto->LockID || !proto->HasFlag(ITEM_FLAG_HAS_LOOT) || item->IsWrapped())
            return nullptr;

        return item;
    }

    // Gives a grayed-out box back to the client without opening it, with the error the core's own
    // handler sends for a locked box. If the box is gone there is nothing to give back.
    void GiveBoxBack(Player* player, ObjectGuid box)
    {
        if (Item* item = player->GetItemByGuid(box))
            player->SendEquipError(EQUIP_ERR_ITEM_LOCKED, item, nullptr);
    }

    // Why a right-click pick failed, as on-screen text (the cast failure packet is held back).
    void ShowFailure(Player* player, SpellCastResult result)
    {
        switch (result)
        {
            case SPELL_FAILED_TRY_AGAIN:      player->GetSession()->SendAreaTriggerMessage("Pick Lock failed. Try again."); break;
            case SPELL_FAILED_LOW_CASTLEVEL:  player->GetSession()->SendAreaTriggerMessage("Your lockpicking skill is too low."); break;
            default:                          player->GetSession()->SendAreaTriggerMessage("Pick Lock failed."); break;
        }
    }
}

namespace ClassTweaks
{
    // CMSG_OPEN_ITEM. Returns false when this module cast Pick Lock in place of the core handler.
    bool LockpickOnOpenItem(Player* player, WorldPacket const& packet)
    {
        if (packet.size() < 2 || !player->IsAlive() || player->m_mover != player)
            return true;

        // Something else is being cast (Hearthstone, a craft, Pick Lock itself): leave it be.
        if (!player->HasSpell(SPELL_PICK_LOCK) || player->IsNonMeleeSpellCast(false, false, true))
            return true;

        // CMSG_OPEN_ITEM is bag, slot. Read in place; the core's handler reads the packet itself.
        uint8 bag = packet.read<uint8>(0);
        uint8 slot = packet.read<uint8>(1);

        Item* item = player->GetItemByPos(bag, slot);
        if (!item || item->IsInTrade() || !IsInBags(item) || !IsLockedBox(item) || !IsPickable(item->GetTemplate()->LockID))
            return true;

        SpellInfo const* pickLock = sSpellMgr->GetSpellInfo(SPELL_PICK_LOCK);
        if (!pickLock)
            return true;

        SpellCastTargets targets;
        targets.SetItemTarget(item);

        // Marked before the cast: a cast with no cast time finishes inside CastSpell, and the
        // cast failure packet is held back while a pick is pending. A failed cast (skill too low,
        // or the lockpicking roll on an orange lock, which happens as the cast starts): give the
        // grayed-out box back and show why.
        ObjectGuid box = item->GetGUID();
        PlayerState* state = GetState(player);
        state->pendingBox = box;
        SpellCastResult result = player->CastSpell(targets, pickLock, nullptr, TRIGGERED_NONE);
        if (result != SPELL_CAST_OK)
        {
            state->pendingBox.Clear();
            GiveBoxBack(player, box);
            ShowFailure(player, result);
        }

        return false;
    }

    // Runs after the cast's effects, so a box Pick Lock or a key just opened is unlocked by now.
    // A right-click pick always opens the box (that's what the player asked for);
    // OpenAfterUnlock covers Pick Lock from the spellbook and skeleton keys.
    void LockpickOnSpellCast(Player* player, Spell* spell, SpellInfo const* spellInfo)
    {
        if (!spellInfo->HasEffect(SPELL_EFFECT_OPEN_LOCK))
            return;

        ObjectGuid const target = spell->m_targets.GetItemTargetGUID();
        bool rightClick = false;
        if (target && player->getClass() == CLASS_ROGUE)
        {
            PlayerState* state = GetState(player);
            rightClick = state->pendingBox == target;
            if (rightClick)
                state->pendingBox.Clear();
        }

        if (!rightClick && !config.lockpickOpenAfterUnlock)
            return;

        bool opened = false;
        if (Item* item = OwnBoxTarget(spell, player))
            if (!item->IsLocked())
                opened = OpenBox(player, item);

        if (rightClick && !opened)
            GiveBoxBack(player, target);
    }

    // A right-click Pick Lock that was interrupted: give the grayed-out box back.
    void LockpickOnSpellCastCancel(Player* player, Spell* spell)
    {
        if (spell->GetSpellInfo()->Id != SPELL_PICK_LOCK)
            return;

        ObjectGuid const target = spell->m_targets.GetItemTargetGUID();
        PlayerState* state = GetState(player);
        if (!target || state->pendingBox != target)
            return;

        state->pendingBox.Clear();
        GiveBoxBack(player, target);
    }

    // SMSG_CAST_FAILED about to go to a rogue. Returns false to hold back the failure of a
    // right-click Pick Lock (cast count 0: the client didn't start it), which crashes the client.
    bool LockpickOnCastFailedPacket(Player* player, WorldPacket const& packet)
    {
        // castCount (uint8), spellId (uint32), result (uint8), ...
        if (packet.size() < 6 || packet.read<uint8>(0) != 0 || packet.read<uint32>(1) != SPELL_PICK_LOCK)
            return true;

        return !GetState(player)->pendingBox;
    }

    // Safety net: a right-click Pick Lock that ended without the cast or cancel hook running.
    // No Pick Lock being cast any more means the pick is over. Only runs while a pick is pending.
    void LockpickOnUpdate(Player* player, PlayerState* state)
    {
        Spell const* current = player->GetCurrentSpell(CURRENT_GENERIC_SPELL);
        if (current && current->GetSpellInfo()->Id == SPELL_PICK_LOCK)
            return;

        ObjectGuid box = state->pendingBox;
        state->pendingBox.Clear();
        GiveBoxBack(player, box);
    }
}
