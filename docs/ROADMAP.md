# Lantern Farm roadmap

Rick and Lumen made Lantern Farm an official project.

## Goal

Finish Year 1: all four seasons playable, then settle into daily play sessions.

## Now

Year 1 winter is in play. The east market town is in: stall, honour store, and forge, east of the cabin. Open work lives in the Priorities table below; High rows are what comes next.

## Today (2026-12-03)

The Priorities table is now the single source of truth: every loose open roadmap item was folded into it. Details for the day's farm work live in "In (2026-12-03)" and in the table.

### Done

- One guaranteed full runestone floor each season on a floor from 6 to 9, with exactly one Pure Runestone Ore. Other floors keep their usual odds.
- Every winter has a guaranteed aurora night, picked from the weather seed; the forecast shows it ahead of time. A save already in winter picks the night from the next day on, so past days do not change.
- The forecast strip and the top bar draw an aurora icon (a night sky with green and teal ribbons) instead of falling back to the sun.
- The honour store sells a basic hoe (20G), watering can (25G), shovel (20G) and axe (25G), and wood at 25G each. The pickaxe stays 40G, unlocked after the mine, up to two on the farm.
- New games start with one watering can, not two. Existing saves were left as they were. The copper watering can (and other forged tool tiers) already existed.
- Walking to the cabin table names it correctly: an empty tile, a Crafting Table, or the Creation Table.
- `take` and `drop` accept a tool's forge tier, including `drop watering can (copper) 1` and `take watering can (basic)`, as well as `copper watering can`. A bare name is refused if more than one tier is there.
- `give <item> <n> to <player>` hands items to the other player when you share a tile. It is free, and it is not a legal action if their backpack cannot hold the gift.

### In progress

None right now. Sprinklers, herbicide, and true Alternating turn order are In (2026-12-05). The next build is the remaining High rows of the Priorities table (the mobile web UI and the rest). Time-mechanics follow-ups are listed there and in [Time mechanics (WIP)](#time-mechanics-wip).

### Still open

Open bugs stay in the Bugs table. All other open work is in the Priorities table.

## Time mechanics (WIP)

Agreed 2026-12-02 by Rick and Lumen, with the stay-up rules agreed later the same day. The clock lives in `daytime.py`, and the numbers live in `rules.json` under `time`. This is the working note for what was agreed, what shipped, and what is still to come.

### Agreed design

- Each player has their own clock. A day is 240 game minutes, shown as a 24-hour clock (one game minute is 6 real minutes, so minute 60 is 06:00 and minute 120 is 12:00). You can stay up past minute 240; the extra minutes roll onto the next morning's clock (minute 260 is 02:00, and that stretch of morning is already gone). Both of you still end the day together: it turns when you have both ended your turn or passed out. Each of you can wake at a different time. Old saves start at sunrise with no sleep debt.
- Most actions cost 2 game minutes per energy (`time.minutes_per_energy` in `rules.json`). Walking costs 1 minute per energy (`walk_minutes_per_energy`), so one tile is 5 energy and 5 minutes, and is not doubled at night (`walk_night_double` is false). Free actions (looking, eating, ending or passing the turn) cost no minutes. Other outdoor actions at night still take double minutes (4 per energy). Why 2 for work: 120 energy fills a 240-minute day; summer daylight is about 80 energy of that work, winter about 43, so time is the gentle limit and tools that save minutes (energy stays flat) are the upgrade. Walking stays cheaper so a watering day does not burn the night just getting around the farm.
- Daylight follows the season and is centred on midday (minute 120) in every season. Spring and autumn run from 06:00 to 18:00 (minutes 60–180), summer from 04:00 to 20:00 (40–200), and winter from 07:42 to 16:18 (77–163). Rick's first idea of 55/215 would have centred on 135; we centred on 120.
- Outdoor actions between sunset and sunrise take double the minutes, not the energy. Outdoors is the farm, the hills and the town. The cabin and the mine are indoors, so they never double.
- You need 80 minutes of sleep. Sleep is the longer of: the minutes from bedtime until the next sunrise, and 80 minutes minus any time you have been awake past 16 hours (160 minutes). An early night still sleeps through to sunrise. A late wake can sleep in past sunrise. Minutes between sunrise and sunset count at `time.day_sleep_factor` (0.5) toward the 80 and toward clearing debt; night minutes count fully. Herbal tea drunk that day makes daytime minutes count fully (`time.tea_negates_day_sleep_penalty`), wherever you sleep, and still grants the +10 cabin bonus. Wake time still follows the wall-clock minutes you slept. Each full 10 minutes short of 80 effective minutes costs 5 max energy the next day (`time.sleep_debt_per_10`). Less than 10 minutes short costs nothing and changes nothing. The penalty is sleep debt: it stacks night after night. Extra effective minutes past 80 repay it at 5 minutes per 10 debt (`time.debt_repay_minutes_per_10`); a night of exactly 80 does not wipe leftover debt. Debt lowers the energy cap, so Promise Rings, the Ring of Self-Reliance and cabin comforts all sit on top of the lowered cap.
- After 16 hours awake, each further minute awake is subtracted from the 80 minutes of rest you can still get. If you woke at sunrise, that cut matches the shrinking sunrise window, so it is not counted twice.
- At 24 hours awake (240 minutes since you last woke) you pass out where you stand for 12 hours, then wake at the next sunrise after those 12 hours, at the cabin bed, even from the mine or a sleeping bag and even if the season changes. No comforts and no homesickness from that night. The whole window is scored like any other sleep, so daylight counts half and extra effective minutes past 80 can repay debt. `look` and the web clock say "up longer than 24 hours" instead of "past midnight".
- Sleep debt of 100 or more after a night's sleep is the same 12-hour pass-out, then wake at the next sunrise after those 12 hours, at the cabin bed.
- `look` and the web page show the time (and "past midnight" if you stayed up, or "up longer than 24 hours" once you have been awake a full day), sunrise and sunset, how long you have been awake, your sleep debt, a preview of tonight's sleep, and how soon you would pass out if you kept going. The Notes at the end of `look` spell out these time and sleep rules.

### In so far (LUM-76)

The first version shipped the per-player clock, daylight by season, night doubling outdoors, sleep and debt maths, a hard forced sleep at minute 240, the debt-100 12-hour pass-out, migration of old saves, and the `look` / web preview. A same-day follow-up (Rick, 2026-12-02) replaced the forced sleep: you can stay up past midnight, 16 hours awake cuts tonight's sleep, and 24 hours awake is a 12-hour pass-out at the cabin bed. A further follow-up the same day set ordinary actions to 2 minutes per energy so 120 energy fills a day and daylight is the gentle limit (about 80 energy in summer, 43 in winter); tools that save minutes are the upgrade. Walking was then set to 1 minute per energy (5 minutes a tile) and is not doubled at night, so getting around the farm does not eat the evening the way watering does. A later follow-up the same day made daytime sleep 50% effective (`day_sleep_factor`), scored 24-hour and debt-100 collapses as 12 hours of that sleep then wake at the next sunrise (overriding a bag or a mine season-shift), labelled the clock "up longer than 24 hours" instead of "past midnight", softened debt to −5 per 10 minutes short (`sleep_debt_per_10`), and made leftover debt repay with 5 extra effective minutes past 80 per 10 debt. Tool-tier minute cuts are in: copper 0.85, iron 0.70, gold 0.50, and 0.40 if a tier above gold (such as runestone) exists (`time.tool_minute_factors`). One hook is still open: `lantern_removes_night_penalty` (returns False).

### Later

- A carried lantern removes the night-time minute penalty.
- Food satiety (fast energy now, slow energy over the day) is In (2026-12-03). Slow energy trickles in from energy spent, not from minutes, so Travel boots (walking in 0 minutes) still trickle. See "Idea: satiety, fast and slow energy".
- The recipe pass (garden soup and salad safety net first, then the other gaps) was waiting for satiety, which is now In, so it is unblocked. Done 2026-12-03 (see the Recipe gaps section); the dining table stays out for now.
- Naps, and paying sleep debt back with an early night or a nap, are still open. The older 5:30–21:30 day-length note is superseded by the 240-minute clock above.
- Not started: a minute-based growth or shop clock, time-aware weather, dusk sprites, or a travel-time pass.

## Bugs

New bugs get logged in this section first (this used to be docs/BUGS.md, folded into the roadmap 2026-11-28) instead of being fixed on the spot (Rick, 2026-11-27). We pick from this list on purpose. After weekly usage passes about 50%, only critical bugs get fixed and the rest wait for next week.

Severity: **critical** (blocks play or loses saves), **major** (a feature is broken but there's a workaround), **minor** (cosmetic or inconsistent).

### Open

| Found | Bug | Severity | Notes |
|---|---|---|---|
| 2026-11-29 | Strawberry runners spread onto a neighbouring tile but show the generic seed sprite | minor | Expected: a unique runner sprite (small leaf/runner start). Seen Day 79 at r3c1 next to r3c2. (Rick, 2026-11-29) |
| 2026-11-27 | Several sprites show red fringes where they were cut out for transparency | minor | Visual only. Rick will fix the sprites himself later. |
| 2026-11-27 | Tile selection cursor stays on your old r/c coordinates after changing area (e.g. cabin to farm) | minor | Visual, slight gameplay effect. Expected: follow your current tile or clear on area change. |
| 2026-11-28 | ~~The Day 32 forecast said Day 33 would be rain, but it snowed~~ Not a bug | closed | Working as designed (Rick, 2026-11-28): tomorrow's forecast is 90% accurate and day 7 is 50% (`rules.json` forecast near 0.9, far 0.5), so misses and changes are expected. |
| 2026-11-28 | Storybook pack: on snow days, untilled soil shows only a faint dusting of snow, while tilled soil is properly snow-covered | minor | Visual mismatch (Day 35 screenshot: r1c1, r2c2, r3c1, r3c3 look nearly bare next to r1c2, r2c1, r3c2). Expected: the untilled-soil snow sprite carries about as much snow as tilled soil. |
| 2026-11-28 | Can't carry a partner to bed if they have a sleeping bag | minor | Day 46: Rick was at 4 energy two tiles from the cabin, homesick -40, and asked for a save. `carry <partner> to bed` said he wasn't waiting to be carried, because `player_requested_carry` returns False for anyone with a bag. Expected: a partner who ended their turn away can be carried home even with a bag (the cabin clears homesickness, the bag does not). Workaround used: sleep on the same tile. |
| 2026-11-28 | Safe-floor mine lantern says only "A lantern you can rest by." and never what resting gives | minor | Show the gain in the tile text and legal action (e.g. "rest (up to +25 energy, once per visit)"), matching rules.json rest_energy; energy still caps at 100. |
| 2026-11-28 | Plant (P) picker in the web UI lists seeds sitting in the cabin chest as if plantable; picking one says "No radish seeds in the backpack..." | minor | Only offer backpack seeds in the picker, or grey out chest seeds with "in chest, take first". |
| 2026-11-29 | `wild_mushroom` still has an `eat_energy` value | minor | Found by Rick. Leftover from before the food change; decide what wild mushrooms should do now (cook-only?). |
| 2026-11-29 | Regrowing crops can be picked at ~70% growth every 3 days instead of 4 | minor | From the minmax audit, not yet checked by Lumen. Early picks may give near-full yield on tomato, bean, pea, everbearing. Check the harvest threshold and the yield roll together with the fertilizer row. |
| 2026-11-29 | Fainting from a slime at 0 HP is a free trip out of the mine (+energy) | minor | From the minmax audit, not yet checked. `faint_from_hp` teleports you to the mine entrance with your pack and up to 25 energy, skipping a long climb. Maybe fine as a mercy rule; decide together. |
| 2026-11-29 | Buttered kabocha (kabocha + butter) gives less energy than plain Kabocha soup | minor | Balance, from the minmax audit (42 vs 55 energy), not yet checked. Butter should add, not subtract. |
| 2026-11-29 | June-bearing strawberries: crops.json says year 1 is "for roots and runners", but no runners grow in year 1 | minor | From the minmax audit, not yet checked. Runners are blocked outside the fruiting window, so the plant matures only twice in its life. |
| 2026-11-29 | Only the three jams sell at the stall; every other cooked dish has a dead sell price | minor | From the minmax audit. Not wrong if cooking is meant for energy, but the numbers mislead. Ties into the cooking revamp idea. Also: hills.py still lists old forage sell prices that inventory.py overrides. |

### Fixed

| Found | Bug | Fixed in |
|---|---|---|
| 2026-11-28 | Forecast strip: aurora night has no weather sprite of its own and falls back to the sun icon | 2026-12-03: aurora icon in the forecast strip and the top bar |
| 2026-11-28 | Forecast strip: the snow day shows its caption inline ("snow (soil stays wet, but crops don't grow)"), unlike the other days | 2026-12-02: the forecast and weather word is just "snow", like the other days |
| 2026-11-28 | In the mine, trying to mine with too little energy says "There's nothing to mine here in the mine." | already fixed earlier: says "out of energy" (checked 2026-12-02) |
| 2026-11-28 | The "N energy tomorrow" preview (end-turn tooltip and status line) leaves out the homesickness penalty that will apply, e.g. "100 energy tomorrow" in the sleeping bag on a night away | preview and outlook include homesickness (2026-12-02) |
| 2026-11-28 | The aurora weather tooltip reads "an aurora night (clear, rare)" | tooltip says "an aurora night (clear)" (2026-12-02) |
| 2026-11-28 | Harvest and chest log lines say "2 spinachs" | spinach, corn, rhubarb, zucchini, lettuce stay one word (2026-12-02) |
| 2026-11-28 | Mid-day faint log says the player wakes with "full HP", but HP is restored only up to 50 | faint message states the real HP (2026-12-02) |
| 2026-11-28 | Harvesting a perennial, a regrowing crop, or a frost-bitten plant grants no farming XP | every successful harvest grants farming XP (2026-12-02) |
| 2026-11-29 | End-turn button says "pass out, 50 energy" while carrying a sleeping bag | button and outlook name the bag and the real energy (2026-12-02) |
| 2026-11-28 | Homesickness applies -5 on the very first night away, so a sleeping bag night wakes you at 95 | first night away is free, 2026-12-02 |
| 2026-11-28 | The honour store sells tomato seeds in autumn, but a tomato planted on autumn day 1 was killed by frost on the first snow (Day 33) | tomato seeds not sold in autumn, 2026-12-02 |
| 2026-11-29 | Fertilizer adds nothing on a healthy, fully ripe crop | fertilizer bonus counts above a perfect crop, 2026-12-02 |
| 2026-11-29 | Recipes have two homes: rules.json and inventory.py | recipes live only in rules.json, 2026-12-02 |
| 2026-11-29 | Wild berries make Strawberry jam (90G) instead of Wild berry jam (55G) | wild berries only make wild berry jam, 2026-12-02 |
| 2026-11-28 | The hills have run out of trees: none on any tile by Day 73, so no more wood | tree seeds + autumn chestnut sprouting, 2026-12-02 |
| 2026-12-02 | Listing "plant chestnut / acorn / maple seed" in the hills crashed (`item_label` NameError) | 2026-12-02 |
| 2026-11-28 | Copper pickaxe: the forge offered "copper" again and iron could not be made | per-tool tiers (2026-12-02) |
| 2026-11-28 | The forge could upgrade a tool left in the cabin chest | per-tool tiers (2026-12-02) |
| 2026-11-28 | Forge log line said "at the cabin" instead of "at the forge" | per-tool tiers (2026-12-02) |
| 2026-11-28 | Side panel called a copper pickaxe just "pickaxe" | per-tool tiers (2026-12-02) |
| 2026-11-27 | After `build chest` at cabin r1c2, ground drops on that tile become unreachable | 7c51fd7 |
| 2026-11-27 | Shop shows "everbearing strawberry seed"; everbearing ones are starters | 7c51fd7 |
| 2026-11-27 | E on the cabin door tile didn't leave the cabin | 3f9354c |
| 2026-11-27 | Hands slot rejected every tool except the pickaxe | fb5eb5d |
| 2026-11-27 | Autopass ended the turn immediately; used count never reset; no countdown | 41f9654 |
| 2026-11-27 | Cabin labelled "cabin" instead of r1 c3 | 8279f91 |

### Won't fix

| Found | Report | Reason |
|---|---|---|
| 2026-11-29 | Waking at 0 energy: max homesickness (-50) plus passing out (50) | Intended failure state (Rick, 2026-11-29): you're stranded until your partner comes to carry you home. Depends on the sleeping-bag carry fix. A secret achievement for the first rescue would be cute. |
| 2026-11-27 | Sleeping-close bonus (+5) seemed to go missing on some low-energy nights (Days 14, 19) | Working as designed (Rick, 2026-11-28): only one player needs 10 energy to give the cuddle bonus. On Day 23 Rick ended on 5 and Lumen on 35, and both woke at 105. We'll keep an eye on it. |

## Priorities (draft by Lumen, 2026-11-28; folded up 2026-12-03)

This table is the single source of truth for open and finished work. High means it goes in next; medium means it's wanted soon but waits on something or is bigger; low means it's parked until the game needs it; In means it has shipped. "Why" is the reasoning, so we can argue with it. Detailed design stays in the sections below; each of those sections is pointed to from a row here.

| Priority | Item | Why |
|---|---|---|
| In (2026-12-05) | Sprinklers (copper waters its own plot, iron a row of three, gold a 3×3) | **In (2026-12-05).** All three tiers ship now. Coverage is data-driven (pattern + radius; iron also has an orientation). Sprinklers sit on the crop tile they water and do not block till, plant, or harvest. They do not water in winter. Crafted at the Crafting Table (even before it is upgraded to a Creation Table), not sold for gold. Costs: copper = 4 copper ore + 1 slime goo; iron = 8 iron ore + 4 goo; gold = 16 gold ore + 8 goo. Iron `rotate sprinkler` swaps east-west / north-south. One gold sprinkler at the centre waters the whole 3×3 (the cabin tile is skipped). Priced so full farm automation is a realistic goal by the time you are pushing mine floor 25 together (goo drops from slimes from floor 6 on; a deep day on 21–24 is roughly 400–500G of ore). Solar flares stay later. Design: [Idea: sprinklers](#idea-sprinklers-rick-2026-11-29). |
| In (2026-12-05) | Alternating turn order that truly swaps who starts each dawn | **In (2026-12-05).** Alternating now swaps who goes first each new day. Look and the dawn status line show who is first today. Older saves missing `day_first_player` keep the configured starter for one more day, then start swapping. AI first and Human first are unchanged. Passing out still hands the morning to the other player (and offers `carry <name> to bed` while they sleep it off). Design: [Waking order and passing out](#waking-order-and-passing-out-agreed-with-rick-2026-11-27). |
| In (2026-12-05) | Herbicide | **In (2026-12-05).** Sold in the honour store Fertilizer section for 20G, spring and summer only (same seasons as fertilizer). `herbicide` treats a plot so dandelions and weeds will not sprout there for the rest of the current season (existing weeds still age). One bag per plot per season, 5 energy. A faint pale-mint edge dusting and a few white specks in the lower-left corner mark a treated tile, under the crop; the overlay is a separate file and disappears at season change. Eight plots cost 160G a season. |
| High | Mobile-friendly web UI | Next after fishing (Rick, 2026-11-28). Lets Rick take turns away from the PC, which means more play. |
| High | Dandelions replace farm weeds (two-stage, warm months only, winter hardy) | **In (2026-12-04)** as farm weeds (LUM-116): two stages, same spawn and growth as the old weeds, small in the tile corners. `pluck` gives 1 dandelion (young) or 2 (grown), selling for 1G. Seasonal-only sprouting and two-action clearing at the grown stage stay deferred. Planned earlier as next week; Small change that turns a chore into a little harvest. Design: [Dandelions and wildflowers](#dandelions-and-wildflowers-idea-from-rick-2026-11-28). |
| High | Prairie crocus: first wildflower, pickable and giftable | **In (2026-12-04)** as spring hills forage (LUM-116); sells at the stall (15G) and can be given as a gift. Dandelions are farm weeds, not hills forage. Gates the wildflower sprite in the hills and starts flowers as gifts. Ships in the same pass as dandelions. A later flower-gift comfort bonus (once a day, vases, wilting) is in [Idea: flowers as gifts](#idea-flowers-as-gifts-rick-2026-11-27). The general `give` action is already In. |
| High | Re-tilling after uprooting | Small, and gives the hoe a job after the first till. Design: [Re-tilling after uprooting](#re-tilling-after-uprooting-idea-from-rick-2026-11-28). |
| Medium | Top bar polish in the web UI | Rick, 2026-12-03 (screenshot of the Day 57 bar). (1) Drop the "Playing as Player 1" line; the web player already knows who they are, and it costs a whole line. (2) Rename the energy wording: "slow" becomes "reserve energy" and "fast energy" becomes "instant energy", everywhere (bar, tooltips, Text View notes, food descriptions). (3) Fixed-height top bar so nothing below it shifts when values change from turn to turn (reserve widths for numbers, no wrapping, no lines appearing or vanishing). Roadmap only, not now. |
| High | Clearer hints (sleeping-close warning in the end-turn preview, "inedible until cooked" labels, recipe lookup anywhere) | We've both lost energy or bonuses to rules we couldn't see. Cheap fixes that prevent repeat mistakes. Design: [Clearer hints](#clearer-hints-agreed-with-rick-2026-11-27). |
| High | Overwintering crops | Winter itself is In (Year 1 winter is in play). Still open: garlic, spinach, kale, and winter onion, plus wild onion planted in autumn that sleeps through winter and wakes in spring. |
| Medium | Carried lantern (removes the night-time minute penalty) | The last open hook from the clock (`lantern_removes_night_penalty` still returns False). See [Time mechanics (WIP)](#time-mechanics-wip). |
| Medium | Naps, and paying sleep debt back with an early night or a nap | Sleep debt and the pass-out are In (LUM-76). Naps are still open. See [Time mechanics (WIP)](#time-mechanics-wip) and [Idea: day length, sleep debt and naps](#idea-day-length-sleep-debt-and-naps-rick-2026-11-27). |
| Done | Recipe gaps (garden soup, rhubarb jam, asparagus and peas, succotash, creamed spinach, three sisters, onion pooling, cold dishes) | Shipped 2026-12-03: no crop is an orphan, strawberry milk and the rhubarb strawberry jam take everbearing, and wild onion soup became onion soup. Details: [Recipe gaps](#recipe-gaps-audit-2026-11-27-shipped-2026-12-03). |
| Medium | Cooking revamp and pantry | Nice quality of life once there are more recipes. Follows the recipe gaps. A kitchen upgrade (10 wood) that cooking can pull from automatically. Design: [Idea: cooking revamp](#idea-cooking-revamp-rick-2026-11-27). |
| In (2026-12-03) | Chest upgrades also cost 8 ore per tier | Decided 2026-12-03 (Rick): chests are quality of life, so upgrades are 8 copper, 8 iron and 8 gold, flat — one backpack stack, like the tools. Design: [Idea: 8 ore per upgrade tier](#idea-8-ore-per-upgrade-tier-rick-2026-11-28). |
| Medium | Inventory look (counts on icons) | Small visual polish that makes the bag readable at a glance. Design: [Inventory look](#inventory-look-rick-2026-11-27). |
| Medium | Cabin cats and the hearth rug | First friendly NPCs and very us, but needs the decoration phase and a mouse system first. Design: [Cabin cats and the fire tile](#cabin-cats-and-the-fire-tile-idea-from-rick-2026-11-28). |
| Medium | Cabin decoration (rugs, lanterns, dining table) | The display case is its own row. A small dining table is a kitchen upgrade (+5 energy when you eat there). The chair is still under review. Cellar stairs go at r1c3. See also [Idea: constructable table and chair](#idea-constructable-table-and-chair-rick-2026-11-27) and [Idea: cabin floor plan](#idea-cabin-floor-plan-rick-2026-11-27). |
| Medium | Stone at the honour store (expensive, maybe a daily limit) | Wood at 25G each shipped 2026-12-03. Stone is still open; the mine already gives plenty. Design: [Idea: wood and stone at the honour store](#idea-wood-and-stone-at-the-honour-store-rick-2026-11-28). |
| Medium | Keepsake display case | r3c3 is now Kotatsu's spot and the kotatsu table (built 2026-12-04), so the display case needs a new home. Sentimental and small (5 wood), and our firsts are happening now, so logging them soon matters. Design: [Idea: keepsake display case](#idea-keepsake-display-case-rick-2026-11-27). |
| Medium | Music and sound effects | Being made track by track in Suno; wiring them in is small once there are enough tracks. Aurora-night music is noted under jewellery follow-ups. |
| In (2026-12-03) | Loose-item pickup costs 1 energy and 1 minute | Decided 2026-12-03 (Rick): picking items up off the floor or ground (`take` / `pick up`) costs 1 energy and 1 minute; taking from the chest or stall stays free. The earlier honour-system note is done. A starting loaf of bread to share is still an open idea if the early game feels tight. |
| Medium | Weapons and armor slots | Deeper floors and grey slimes are here now; HP is meant to be a gate. |
| Medium | Mine faint drops your pack | Fixes the slime-faint shortcut in the bug list: fainting still sends you to the entrance, but everything not worn or held drops where you fell. Design: [Idea: mine faint drops your pack](#idea-mine-faint-drops-your-pack-rick-2026-11-29). A later lost-and-found chest on floor 25 is Low. |
| Medium | More slime types deeper in the mine | Grey slimes from floor 6 are In. Other colours can wait until weapons or magic have something to play against. |
| Medium | Further skill uses and XP tuning | Granting, the level cap, and the inventory display are In. Amounts in `rules.json` can still be fine-tuned, and more skills can spend the levels. See [In: skills / XP](#in-skills-xp-rick-2026-11-27-granted-2026-11-27). |
| Medium | Acorn and maple dropped-seed forage overlays | The harvestable chestnut (tiny nuts under the tree) is In. Acorn and maple seed still need their own forage overlays. |
| Medium | Tomato frost-risk hint in autumn | The shop already stops selling tomato seeds in autumn (In, 2026-12-02). A gentle "frost risk" hint on tomato tiles and a forecast marker would make the gamble a choice. Design: [Idea: tomatoes as a gamble](#idea-tomatoes-as-a-gamble-rick-2026-11-28). |
| Low | Localization (language picker, then packs) | Wait until the game is fun in English. Design: [Idea: localization](#idea-later-maybe-localization-scaffold-rick-2026-11-29). |
| Low | Cooking staples at the honour store | Salt, oil, vinegar, flour, sugar, butter, maybe yeast and spices. Small shop change; the staple list belongs in the cooking pass. Design: [Idea: cooking staples at the honour store](#idea-later-cooking-staples-rick-2026-11-29). |
| Low | Lost-and-found chest on mine floor 25 | After faint-drops-your-pack is In. A late-game safety net, maybe a small fee. Design: [Idea: lost-and-found chest, maybe on floor 25](#idea-later-lost-and-found-chest-behind-a-floor-25-boss-rick-2026-11-29). |
| Low | Seed maker | Rick (2026-11-28): not soon. It waits until there are more crops and recipes, so it doesn't collapse the seed economy. Design: [Idea: seed maker](#idea-plants-going-to-seed-seed-maker-rick-2026-11-27). |
| Low | Potatoes as a spring plant (seed potatoes from the first harvest) | Rick (2026-11-28): later. Shop potatoes stay a one-and-done autumn crop. Design: [Idea: potatoes as a spring plant](#idea-seed-potatoes-rick-2026-11-27). |
| Low | Hill orchard leftovers (maple syrup, fruit trees, cuttings, hanami) and maybe tulips | Chestnut, oak and maple seeds, and the autumn chestnut drop, are In. Still open: maple syrup, apple/cherry/pear, cuttings, and cherry-blossom hanami. Design: [Idea: hill orchard](#idea-hill-orchard-rick-2026-11-27) and [Idea: flowers as gifts](#idea-flowers-as-gifts-rick-2026-11-27). |
| Low | Coal in the mine, coal as smelting fuel, and ingots for upgrades | Later, when there is a reason to smelt. Coal rocks would drop 1–3 coal; ingots would replace raw ore for chest and tool upgrades. Design: [Idea: coal and ingots](#idea-coal-and-ingots-rick-2026-11-28). |
| Low | Pottery and painting as winter cabin skills | Cozy winter work: pottery (pots, mugs, jars, tiles, maybe vases) and painting as new skills at the cabin. Design: [Idea: pottery and painting skills](#idea-pottery-and-painting-skills-rick-2026-11-28). |
| Low | Flooring on the farm and in the cabin (paths, maybe a mudroom) | Rick (2026-11-28): later, after decoration. Design: [Idea: flooring](#idea-selectable-flooring-rick-2026-11-28) and [Mudroom](#mudroom-rack-at-r2c1-idea-from-rick-2026-11-28). |
| Low | Tree seeds dropped from chopping | Rick (2026-11-28): later. Design: [Idea: tree seeds dropped from chopping](#idea-trees-drop-seeds-when-chopped-rick-2026-11-28). |
| Low | Snow slows outdoor walking (and later snowshoes) | Walking a tile would cost 1 more energy on snowy days; hiking boots would not apply; snowshoes would cancel the penalty. Design: [Idea: snow slows walking](#idea-snow-slows-walking-rick-2026-11-28). |
| Low | Player colours and tiny avatars | Colour presets or a typed hex, and later tiny SVG avatars. Design: [Idea: player colours and tiny avatars](#idea-player-colours-and-tiny-avatars-rick-2026-11-28). |
| Low | Magic, rune altars, Shatter, waystones, and a homeward rune | Flavour and late-game identity, after fishing and the first runestones. Enchanting is already In, and the Magic skill is In (2026-12-03: seventh skill, XP from Promise Rings and enchants; it unlocks nothing yet, so spell and altar unlocks would be tied to Magic level when built). Still parked: healing and ranged spells, imbued altars, Shatter (splash mining), waystones, and a homeward rune. Design: [Idea: magic system](#idea-magic-system-rick-2026-11-27) and [Idea: rune altars in the mine](#idea-rune-altars-in-the-mine-rick-2026-11-27). |
| Low | Jewellery follow-ups (aurora music, cozy renewal, rings as gifts, further moon-phase jewellery) | Promise Rings, Ringbearer's Call, the ring of self-reliance, and the moon cycle are In. These are the remaining flavour notes. Design: [Rings, jewellery and the moon](#rings-jewellery-and-the-moon-agreed-with-rick-2026-11-27) and [Idea: aurora nights and the ring](#idea-aurora-nights-and-the-ring-rick-2026-11-28-in-2026-12-02-the-promise-ring-ringbearers-call-and-the-anniversary-reminder-are-built-see-in-2026-12-02-aurora-music-and-the-optional-cozy-renewal-moment-are-still-open). |
| Low | Solar flares as a later rare event | Parked until sprinklers are In, then as a rare later event, not the first drought. Design: [Idea: solar flares](#idea-solar-flares-rick-2026-11-29). |
| Low | Bag of holding (rare, gold + 2 runestones at the Creation Table, 16 slots, not upgradeable) | Late-game comfort. Design: [Idea: bag of holding](#bag-of-holding-idea). |
| Low | Cellar furniture (casks, drying racks, worm bin, root bins) | The cellar room itself is In (2026-12-03): 8 wood and 16 stone at r1c3, a bare cobblestone room under the cabin. Furniture comes in a later pass. Design: [Idea: cellar](#cabin-cellar-agreed-with-rick-2026-11-27). Drying rack details (2026-12-04): see [Idea: drying rack](#idea-drying-rack-2026-12-04). |
| Low | Party and mailbox leftovers (mail, invitations, weather cancellations, maybe a cake) | The festival is In. These are leftovers. Design: [Idea: party and mailbox](#party-play-and-the-mailbox-idea-2026-11-27). |
| Low | Time-cycle leftovers (minute-based growth or shop clock, time-aware weather, dusk sprites, travel-time pass) | The action-time clock, tool minutes, and weather skip are In. The carried lantern is Medium. These remaining hooks can wait. Design: [Time mechanics (WIP)](#time-mechanics-wip) and [Idea: action-time day-to-night cycle](#idea-action-time-day-to-night-cycle-rick-2026-11-27). |
| Low | Journal UI export of the event log | The event log itself is In (2026-12-02). A later paper-journal or export view can wait. Design: [Idea: a full game log](#idea-full-game-log-rick-2026-11-28-in-2026-12-02). |
| Low | Day-at-home energy bonus | Rick (2026-11-28): later. Design: [Idea: day-at-home energy bonus](#idea-day-at-home-energy-bonus-rick-2026-11-28). |
| Low | Tent or sleeping bag used out on the map | The sleeping bag itself is In. Sleeping out on the farm or in the hills is still open. Design: [Idea: tent](#idea-tent-and-weather-aware-sleeping-outside-rick-2026-11-28). |
| Low | Open design questions (homesickness vs sleep debt, 3–4 players, food storage, per-crop water and fertilizer, hibernate together) | Parked questions, not a build. Also holds leftovers from granular growth (mixed jam berries, fertilizer prices, pack stack cap) and the note that when we hibernate, both players take a break together. Design: [Open design questions](#open-design-questions-2026-11-27) and [Design principle: no mandatory nutrition](#design-principle-no-mandatory-nutrition-rick-2026-11-27). |
| Low | Cabin comfort upgrades (fireplace fuel storage, propane stove, well-rested bed) | Listed in Next. Fuel storage keeps wood by the fireplace; a shop-bought propane stove cooks without chopping; a well-rested bed is +5 when you sleep in it above 10 energy. Together rest is already In and stays a separate bonus. |
| Low | Trash or scrap bin for unused items | Clutter isn't a problem yet with the 24-slot chest. Maybe a scrap bin, or selling junk at the forge for a coin or two. Design: [Small quality-of-life ideas](#small-quality-of-life-ideas-2026-11-27). |
| Low | Emoji shortcodes in notes | Tiny and fun; a filler task for any spare moment (`:green_heart:` becomes 💚). Design: [Small quality-of-life ideas](#small-quality-of-life-ideas-2026-11-27). |
| Low | Yearly wet/dry season variants | Parked leftover, with hints so the year-to-year change is readable. |
| Low | Coffee (+40 energy now, with a sleep penalty) | Herbal tea is already in the shop. |
| Low | Winter market stall or special order board | Occasionally buys a cooked meal. |
| Low | Befriending slimes (and maybe moving slimes) | Flavour, after more slime types. Speak with Creature, a hills pen, and slow one-tile moves. Design: [Idea: befriending slimes](#idea-befriending-slimes-rick-2026-11-27). |
| In | Fishing (the hills pond, rod and bait, weather odds, worms, ice fishing, the fish book, and the Magic Fishing Rod) | In 2026-12-03. The centre hills tile is a pond; `fish` uses the leftmost bait (10 energy, 15 in storms), `dig worms` on farm plots, 16 fish in four season sets (winter is ice fishing), a sixth skill (fishing), light weekly overfishing pressure, fish sell at the stall and cook into grilled fish or fish chowder, and the Magic rod is a Creation Table enchant (fishing 7, 10 runestones). Deferred: crafted scrap bait and the worm bin. Design and numbers: [Fishing (design, agreed 2026-12-02)](#fishing-design-agreed-2026-12-02). |
| In | Mine elevators (a car on floor 1, repairable stops on floors 5, 10, 15 and 20, a final platform on floor 25) | In 2026-12-03. The floor 1 car is always in the centre; each stop starts broken and `repair elevator` costs 5 wood (and 10 energy); once repaired, `elevator <floor>` on the car rides to any repaired stop and `elevator 1` rides back. Repairs are shared and last through season resets. Replaces the old scaffold idea. Design: [Mine elevators (built 2026-12-03)](#mine-elevators-built-2026-12-03). |
| In | Guaranteed runestone floor each season (one of floors 6–9, one Pure Runestone Ore) | In 2026-12-03. Deterministic from the weather seed and season, resets with the season. Design notes in [Idea: more runestones](#idea-more-runestones-rick-2026-11-27-in-2026-12-02-1-3-ore-per-rock-and-the-1-in-10-pure-ore-drop-are-built). |
| In | Guaranteed winter aurora, with an accurate forecast and an aurora weather icon | In 2026-12-03. Deterministic from the weather seed; mid-winter current saves still get a future aurora if none remains, without rewriting already-past days. The forecast no longer falls back to a sun icon. |
| In | Honour store sells the hoe, watering can, shovel, and axe | In 2026-12-03. Prices: hoe 20G, watering can 25G, shovel 20G, axe 25G (pickaxe was already 40G). Design: [One watering can, and the shop should sell tools](#one-watering-can-base-tools-in-the-shop-idea-from-rick-2026-11-28-in-2026-12-03). |
| In | Start with one watering can (not two) | In 2026-12-03. Partners share the one can until a second is bought or forged. |
| In | Creation Table move message names the table that is actually there | In 2026-12-03. "already here" and the after-move line no longer always said "Creation Table." |
| In | Take and drop can name a tool's forge tier; `give <item> <n> to <player>` | In 2026-12-03. Unqualified take/drop is refused when mixed tiers share a tile. Give is free, pack-only, same tile (including a mine floor), and not legal if the other pack is full. |
| In | Unique tools, including the copper watering can | In 2026-11-27 / 2026-12-02 (copper can already existed before 2026-12-03). Iron waters a 1×2, gold a plus shape. |
| In | Snow days pause crop growth | Confirmed 2026-12-03 (`weather.no_growth` includes snow). Was listed as Check. Design: [Idea: snow days pause plant growth](#idea-snow-days-pause-plant-growth-rick-2026-11-26-in-confirmed-2026-12-03). |
| In | Full game event log | In 2026-12-02. Saved with the game; every action and its outcome. A later journal UI is Low. Design: [Idea: a full game log](#idea-full-game-log-rick-2026-11-28-in-2026-12-02). |
| In | Streamer mode (hide private names and notes on the public site) | In 2026-12-02, as [LUM-82](https://github.com/lumen-uwu/lantern-farm/issues/82). |
| In | Sleeping bag (honour store, 120G) and homesickness | In 2026-11-27. A night away builds homesickness (the first night is free, as of 2026-12-02). The old "wake with 50" / fibre-craft notes were stale. A tent or weather-aware night outside is still Low. Design: [In: sleeping-bag homesickness](#in-sleeping-bag-homesickness-rick-2026-11-27-built-2026-11-27). |
| In | Winter as a season (snow, shorter days, indoor work) | In, and Year 1 winter is in play as of 2026-12-03. Overwintering crops stay High. |
| In | Action-time clock, tool minutes, and weather skip | In 2026-11-27 / 2026-12-02. 16-hour day, 5-minute ticks, slower tools at night, weather skip at 20:00 (LUM-82). Leftovers (day-night cycle, watch, evening fishing) stay Low. See [Time mechanics (WIP)](#time-mechanics-wip). |
| In | Runestone ore on floors 1–3 and 1-in-10 Pure Runestone Ore | In 2026-12-02, including the mid-season current-save roll. A guaranteed floor among 6–9 is the 2026-12-03 follow-up, also In. |
| In | Moon cycle, Promise Rings, Ringbearer's Call, and the ring of self-reliance | In 2026-12-02. Remaining jewellery flavour is Low. Design: [Rings, jewellery and the moon](#rings-jewellery-and-the-moon-agreed-with-rick-2026-11-27) and [Idea: aurora nights and the ring](#idea-aurora-nights-and-the-ring-rick-2026-11-28-in-2026-12-02-the-promise-ring-ringbearers-call-and-the-anniversary-reminder-are-built-see-in-2026-12-02-aurora-music-and-the-optional-cozy-renewal-moment-are-still-open). |
| In | Skills / XP (granting, the level cap, and the inventory display) | In 2026-11-27 (granted the same day). Further uses and XP tuning stay Medium. See [In: skills / XP](#in-skills-xp-rick-2026-11-27-granted-2026-11-27). |
| In | Chest | In 2026-11-27. See [In: chest redesign](#in-chest-redesign-rick-2026-11-27-built-2026-11-27). |
| In | Cabin floors, per-kind trees and wood, honour-store tree seeds, harvestable chestnut | In 2026-11-27 / 2026-12-02. Acorn and maple forage overlays stay Medium; maple syrup, fruit trees and hanami stay Low. |
| In | Basic crafting / Creation Table (5 wood to build the Crafting Table, then 2 runestone ore to upgrade) | In 2026-11-27 / 2026-12-02. Design: [Idea: basic crafting table first](#idea-basic-crafting-table-first-rick-2026-11-27-in-2026-12-02). The move-message fix is the 2026-12-03 follow-up, also In. |
| In | Autumn festival and crate delivery | In. Party leftovers stay Low. |
| In | Firsts (together and alone), crop quality | In. The keepsake case that would show them is Medium. |
| In | Import a save in the web UI | In 2026-12-02 (LUM-81). Export as lantern-farm-N.json was already In (2026-11-28). |
| In | Text-to-speech and audio cues | In 2026-11-28, including the web toggle and a local Piper install. |
| In | New-game picker, per-save settings, and the cabin panorama | In 2026-11-29. Defaults are Human first, Watering Cans. |
| In | Per-save starting-player and turn-order settings | In 2026-11-27. Alternating still needs a true swap (High, above). |
| In | Art, music tracks in Suno, and the first storybook pages | In and ongoing. |

## In (2026-12-03)

Shipped in two small passes, then this roadmap cleanup.

- **Guaranteed runestone floor.** Each season, one of mine floors 6–9 is a full runestone room (except the hidden ladder stone), with exactly one Pure Runestone Ore on that floor. Deterministic from the weather seed and season, and it resets with the season.
- **Guaranteed winter aurora.** Each winter has at least one aurora night, rolled from the weather seed. The forecast is accurate, and it has its own weather icon (it no longer falls back to a sun). Mid-winter current saves still get a future aurora if none remains, without rewriting already-past days.
- **Honour store basic tools, and one starting watering can.** The shop now sells a hoe (20G), watering can (25G), shovel (20G), and axe (25G). The pickaxe was already 40G. New games start with one watering can, not two. The copper watering can was already in the unique-tools pass.
- **Creation Table move message.** Moving a table, or being told it is already here, now names the table that is actually on that tile.
- **Tiered take and drop, and give.** You can name a can or tool's forge tier when you take or drop it. Unqualified take/drop is refused when mixed tiers share a tile. `give <item> <n> to <player>` is a free, pack-only handoff on the same tile (including a mine floor), and it is not legal if the other pack is full.
- **Snow days pause crop growth.** Confirmed in `rules.json` (`weather.no_growth` includes snow); this had been listed as Check.
- **Mine elevators.** A car always stands in the centre of floor 1; floors 5, 10, 15 and 20 have a broken elevator stop and floor 25 a final platform, each repaired with 5 wood (`repair elevator`); `elevator <floor>` rides between floor 1 and any repaired stop. Repairs are shared and persist through season resets.
- **Fast and slow energy (food satiety).** Every food now has fast energy (refills at once), slow energy (banked in a second softer bar, up to 50, and trickling into your energy as you work), and sometimes a crash. Rules, agreed with Rick:
  - Fast and slow both stop at the base cap, 100 (120 with a Ring of Self-Reliance, less sleep debt). They never top you up into a morning comfort bonus.
  - The trickle is energy-based: 1 slow point per 2 energy spent. Walking counts, so Travel boots (0 minutes a tile, but the step still costs energy) still trickle. 50 slow is about a day of work.
  - A crash is negative slow energy (floor -20) and is harsh: it ticks energy off as you work. A sugar crash never takes energy below 5 (crash ticks stop at 5, and if you are already below 5 the crash does not lower you). Jam toast crash 15, jams 10 to 12, strawberries 6 to 8, strawberry milk 10.
  - Food with a crash cannot be eaten at full energy (at or above the base cap). Slow food with no crash still can, to bank it, until the bar is full.
  - Slow and crash clear at dawn. 3 meals a day (was 2 snacks), shown as `Meals eaten today: n/3`.
  - Raw fish is not eaten raw. Fish dishes are per tier (small, protein, fatty fish): a sashimi (made at the kitchen with no stove wood, 5 energy), a grilled fish and a chowder for each, nine in all, with +8 fast on every chowder. Each has its own sprite in both styles. Old per-fish and generic dishes migrate to the tier dish (see RULES.md, Fish tiers).
  - Buttered kabocha is 22 fast + 34 slow. The orphan crops were closed by the recipe pass (2026-12-03); the dining table stays out for now.
  - Shown in the Text View, the HUD (a softer slow bar, or `crash -n`), and each Eat button and the recipe book.
- **In (2026-12-05):** sprinklers (all three tiers: copper own plot, iron a rotatable row of three, gold a 3×3, crafted from the matching ore plus slime goo, no winter watering); herbicide (20G, spring/summer, blocks new weeds until season change); Alternating turn order that truly swaps who starts each dawn. Solar flares stay parked until later.

## In (2026-12-05)

- **Alternating turn order.** Whoever went first one day goes second the next. Look and the dawn status line show who is first today (`Name first today`). Older saves keep the configured starter for one more dawn.
- **Herbicide.** 20G in the honour store Fertilizer section, spring and summer. Treats a plot so new dandelions will not sprout there until the season changes. Existing weeds still age. 5 energy, one bag per plot per season (160G to cover the eight plots). Storybook art: item icon and a separate faint mint edge-dust overlay with a few white specks in the lower-left weed corner, under the crop.
- **Sprinklers, all three tiers.** Crafted at the Crafting Table (5 energy; the table does not have to be upgraded). Copper (4 copper ore + 1 goo) waters its own plot; iron (8 iron ore + 4 goo) waters a 3-tile line and can be rotated for free; gold (16 gold ore + 8 goo) waters the 3×3 centred on itself. They sit on the crop tile, do not block till/plant/harvest, and do not water in winter. Place and pick up cost 5 energy. `goo` is the slime item (alias `slime`). Priced as a late-mine goal on the way to floor 25 together. Storybook art: one item icon and one placed sprite per tier, plus a cheap axis-line cue on the iron overlays for orientation.
- Solar flares remain a later rare event, now unblocked.

## In (2026-12-02)

- Time mechanics, first version (LUM-76, Rick and Lumen's design). `daytime.py` holds the clock; numbers live in `rules.json` `time`. Each player has a 240-minute day shown as a 24-hour clock. Actions first cost 1 minute per energy (walking: 1 per tile); a same-day follow-up set ordinary actions to 2 minutes per energy (`time.minutes_per_energy`) so 120 energy fills a day, then set walking to 1 minute per energy with no night doubling (`walk_minutes_per_energy`, `walk_night_double`). Other outdoor actions at night still cost double minutes. Daylight: spring and autumn 60 to 180, summer 40 to 200, winter 77 to 163 (all centred on 120; Rick's first idea of 55/215 centred on 135). Sleep needs 80 minutes and you wake at sunrise; each full 10 minutes short is -10 max energy as stacking sleep debt, cleared by a full sleep. Minute 240 awake first forced sleep where you stood; a same-day follow-up (Rick) replaced that: you can stay up past midnight, 16 hours awake cuts tonight's sleep, and 24 hours awake is a 12-hour pass-out at the cabin bed. Debt of 100 is still a 12-hour pass-out at home (wake at sunrise + 120 minutes, debt reset to 50, no comforts). Daytime sleep is 50% effective (`day_sleep_factor`); sleep debt is −5 per 10 minutes short and repays with extra sleep past 80; a 24-hour or debt-100 collapse wakes at the next sunrise at the cabin bed even from the mine or a bag, and `look` says "up longer than 24 hours". Hooks only: `tool_minute_factor` (tool tiers shave minutes) and `lantern_removes_night_penalty`. Old saves start at sunrise with no debt. Not yet: naps, a minute-based growth or shop clock, a time-aware weather change, and sprites for dusk.

- Moon cycle (Rick and Lumen, agreed 2026-11-27, built 2026-12-02): five phases, one a day, so three cycles per 15-day season; deterministic from the absolute day (day 1 is a new moon). Phase shows in `look` ("Moon: ..."), the forecast lines and tiles, and the web status bar. The moon indicator uses small inline SVG icons that work in both art styles. The dark crescent is lit on the left on odd cycles and on the right on even cycles (the name stays "dark crescent"; the tooltip can say which side). New and full moons can gate more crafts and events later (night foraging, mushroom flushes).
- Runestone drops (Rick, 2026-11-28; built 2026-12-02): a runestone rock gives 1-3 runestone ore, or on a 1-in-10 roll 1 Pure Runestone Ore instead. Rates are in `rules.json` (`mine.runestone_drop`: min 1, max 3, pure_chance 10). The pickaxe yield enchant only adds to ordinary ore. The depth tally was not needed to pick 1-3.
- Pure Runestone Ore: new item `pure_runestone_ore`, sells for 150G. Perfectly smooth, no markings.
- Promise Rings (Rick and Lumen, decided 2026-11-28 and 2026-12-02; built 2026-12-02): `carve promise ring` at the Creation Table, aurora night only, both players on the table tile, 1 Pure Runestone Ore and 40 energy from the carver (`rules.json` `rings.promise`). Each player gets one ring, which waits in their backpack until put on; the rings are stamped with the forge day (shown in the tooltip). They give no stat bonus. The game has no vow text or ceremony; the vows stay between the players. Neither player may already own a Promise Ring or be wearing the ring of self-reliance.
- Sleeping close now needs rings: partnership is always possible, but the +5 comfort bonus is made magic under the aurora. It applies only when both players wear Promise Rings from the same forging (plus the old cabin and energy conditions). Old saves lose the bonus until they forge a pair; a fresh save is planned.
- Ringbearer's Call: `call ringbearer` (a legal action while a charge is ready), free, teleports you to the other ringbearer's tile in any area, including the mine and hills. Both players must be wearing their Promise Rings. The first charge is ready at forging, refreshes on every anniversary of the forge day (one game year, 60 days), and charges do not stack. The week before the anniversary, `look` and the web show a gentle reminder, and the forecast marks the day.
- Ring of self-reliance: `carve ring of self-reliance`, alone at the Creation Table on a new moon night, 1 Pure Runestone Ore and 40 energy. Worn, it gives a flat +20 to your energy cap (wake energy, food and lantern rest fill to the higher cap). It cannot be carved while wearing a Promise Ring, and a Promise Ring pair cannot be forged while either player wears it. It can be taken off at any time.
- Ring slot (decision): rings go in their own worn slot, next to clothes, boots and hands, rather than the hands slot. The hands slot holds a tool, so a ring there would be knocked off every time someone picked up the pickaxe. One ring slot also means the two rings exclude each other with no extra rule. The planned second ring slot and necklace are still open.
- Art: Storybook pure runestone ore, Promise Ring and ring of self-reliance are image-generated (keyed with `sources/ring_items_key.py`); Classic ones are drawn in code (`static/classic/sources/draw_rings.py`).
- Recipe pass deferred (Rick's call, 2026-12-02): the recipe fix waited for the action-time cycle and food satiety. Both are In now (satiety 2026-12-03), so the recipe pass is next in line. Orphan crops were closed by it on 2026-12-03, and the dining table stays out.
- Cabin floors: `lay chestnut|oak|maple floor` in the cabin for 1 matching wood and 10 energy; old saves keep the original floor. This is the first slice of "selectable flooring" below (wood floors only; tile, stone and honour-store floors are still open). Art: Storybook floors are image-generated, Classic floors are drawn in code (`static/classic/sources/draw_wood.py`).
- Wood kinds: a grown tree gives its own wood (chestnut, oak, maple); old plain wood and all current wood costs still work with any wood. Floors that need a specific kind are in; furniture comes next. Art: Storybook log icons are image-generated (like the trees), Classic ones are drawn in code (`static/classic/sources/draw_wood.py`).
- Tree art per kind: chestnut, oak and maple each have their own sapling, young, grown and stump sprites, with snow twins, in both art styles. Sprite keys carry the kind (`hills_grass_tree_oak_grown`); a pack without a kind sprite falls back to the generic tree. Mushroom logs stay generic. Storybook art is image-generated in the existing style (prompts in `static/packs/storybook/sources/tree_kinds_prompts.md`); Classic art is drawn in code (`static/classic/sources/draw_trees.py`). Kind-specific wood and the inventory art for acorn, chestnut and maple seed are in. The Storybook summer maple stump was redrawn to match the snow stump.
- Harvestable chestnut: a grown chestnut tree with a forageable chestnut uses a harvestable-tree sprite (a few tiny chestnuts on the ground under the tree) in both packs, not the old flat forage overlay. Sprite key ends in `_nuts` (`hills_grass_tree_chestnut_grown_nuts`) and falls back to the plain grown tree if that art is missing. A chestnut on bare grass or under another tree still uses the overlay. Still to do: dropped-seed forage overlays for acorn and maple seed.
- `P` plants in the hills and cycles tree seeds the same way the farm cycles crop seeds.
- Trees do not grow in winter (saplings, young trees, stumps); they resume in spring.
- End-turn note length is a farm setting (default 400, 100 to 1000) and cuts end with an ellipsis at a word boundary.
- Minor fixes: end-turn button and outlook show the real energy tomorrow (sleeping bag, homesickness); faint wording; aurora tooltip; farming XP on every harvest; uncountable crop plurals.
- Tool tiers in `take`/`drop`: `take copper hoe 1` takes the copper one (it used to take whichever stack came last), a missing tier is refused clearly, and mixed-tier stacks get their own legal actions.
- Enchants survive moving: dropping, taking or boxing an enchanted tool or boots no longer wipes the enchant.
- Homesickness: the first night away is free (a bag wakes you at 100); the penalty starts on the second night in a row (-5, then -10, capped at -50). A night saved by home-is-where-the-heart-is does not count. Old saves keep what they have.
- Tomato seeds are not sold in autumn (`shop_last_season` in crops.json; tomatoes already in the ground still ripen into early autumn).
- Fertilizer now counts on a healthy, fully ripe crop: the harvest bonus can lift yield quality above 1.0, so yield-boost always gives the best yield and general fertilizer improves the odds.
- Recipes live only in rules.json. The four that had been Python-only (rhubarb strawberry jam, garden salad, roasted potatoes, pumpkin soup) were moved there.
- Wild berries no longer count toward strawberry jam; they still make their own wild berry jam.
- `item_label` crash: humanizing "plant chestnut / acorn / maple seed" in the hills no longer raises a NameError.

- Streamer mode (Rick): a Privacy toggle in Settings swaps every player name and id on screen for "Player 1" and "Player 2" (or nicknames you type), in the log, notes, journal, side panel, tooltips, legal action labels and the page title. It is per browser (localStorage) and only changes what the page shows: saves, the command line and the MCP keep real names. Not covered: the address bar (`?player=` in the URL) and text you type yourself.
- Trees: chestnut, oak, and maple. The honour store sells tree seeds spring to autumn (chestnut 40G, acorn 30G, maple seed 35G) to plant on empty hills grass. Stumps keep their kind. One or two chestnut saplings sprout each autumn on their own.
- Chestnut harvest: a grown chestnut tree drops one chestnut each autumn. Forage it, roast it at the kitchen (roasted chestnuts), or plant it. A callback to Rick and Lumen's chestnut date.
- Unique tools: every hoe, watering can, axe, shovel and pickaxe carries its own forge tier on the item. The forge only upgrades a tool you carry (hands or backpack), and it upgrades the copy you would use (hands first, then your best one in the backpack). Ore can still come from the chest. The shovel can now be forged too: unearthing costs 5 / 4 / 3 / 2 energy by tier (a hills stump 20 / 16 / 12 / 8). Old saves move the farm-wide tiers onto the tools they already have.

- Two-stage cabin table (Rick, decided 2026-12-02): new games start with an empty tile at cabin row 2 col 2. Standing there, `build table` spends 5 wood and 25 energy (`rules.json` `creation.table.build`, `action_energy.build_table`) and places a Crafting Table. Standing there again, `upgrade table` spends 2 runestone ore and 5 energy (`creation.table.upgrade`, `action_energy.upgrade_table`) and turns it into the Creation Table. Runestone crafting, enchants and ring carving stay locked until that upgrade. The Crafting Table is only the base stage for now (no separate basic recipes). Existing saves that already have `table_built` keep the Creation Table. Art: Storybook Crafting Table is Rick's painted table without the two runestones; Classic is the same SVG table without those decorations; stage 2 keeps the existing Creation Table art in both packs.
- Dark crescent sides (Rick, 2026-12-02): odd cycles show the crescent lit on the left, even cycles on the right.

## In (2026-11-27)

- Creation Table at cabin row 2 col 2, free to build. Craft runestones from runestone ore any day (1 ore, 5 energy). Replaced on 2026-12-02 by the two-stage Crafting Table / Creation Table (see In (2026-12-02)); existing saves that already had it keep the Creation Table.
- Inventory window (I, and a button left of Chest): clothes, boots, and hands plus the four general backpack slots. Art style lives in Settings. Leather boots are equipped on migrate so walking still costs 5. The cabin chest now costs 5 wood and 25 energy to build.
- Hiking boots (50G at the honour store) cost 4 energy in the hills and the mine. Nimble (overall level 10, 10 runestones, 100 energy, Creation Table on an aurora night) subtracts 1 from a paid step; cabin walking stays free.
- Cosmetic clothes via `starting_clothes` in the player config. Lumen starts in a blue sweater; the other farm player can start in a green hoodie the same way.
- XP is granted from the `xp` table during play. Skill levels cap at 10; overall level uses the same thresholds on total XP. Progress is shown in the inventory window.
- Aurora nights: very rare clear weather in autumn and winter only, always forecast accurately, cheap veil over the map.
- Pickaxe Improved Yield and Superior Yield, worked at the Creation Table on aurora nights.

## Next

See the High rows of the Priorities table. Detailed notes for those features live in the design sections below.

## Later

Parked items also live in the Priorities table (Medium and Low). Design notes from `docs/plan-hills-and-mine.md` and `docs/granular-growth.md` that still matter are in the idea sections below, each with a table row.

## Mine elevators (built 2026-12-03)

Priority: In — see the Priorities table. The old scaffold idea (1 wood per scaffold, 2 wood for the elevator, maybe 2 stone per scaffold) was replaced by this design.

- Floor 1 always has an elevator car in the centre tile. Floors 5, 10, 15 and 20 have an elevator stop in the centre (rails around a shaft going down), broken when first reached. Floor 25 has a final platform (rails, solid boards, no shaft) and is the last stop.
- `repair elevator` on a broken stop or the platform costs 5 wood from the backpack and 10 energy. Once repaired, `elevator <floor>` (or `ride elevator <floor>`) on the floor 1 car rides to the centre of any repaired stop for 5 energy; from a repaired stop `elevator 1` rides back up. Stops do not ride to each other.
- Repairs live in the save (`mine_elevator.repaired`), are shared by both players, and last through season resets, while the rest of the mine re-rolls. Older saves get an empty default, and any rock, shaft, ladder or lantern that sat in the centre of an old floor is moved aside.
- No rock, hidden-ladder stone, ladder, lantern or shaft up is ever placed in the centre of floor 1 or a fifth floor, and the guaranteed runestone floor (6 to 9) is unaffected.
- Art: the floor 1 car is Storybook `mine_elevator.png`; new Storybook and Classic sprites exist for the stop and the final platform; a repaired stop shows the car on it.
- Waystones and a homeward rune (see the magic idea) are still a later alternative.

## Idea: sprinklers (Rick, 2026-11-29)
Priority: In (2026-12-05).

Stardew-style sprinklers that water tiles every morning. Agreed 2026-12-03: copper waters its own plot, iron a row of three, gold a 3×3. (An earlier sketch used a plus of 5 for iron and a full 9 for gold.) Built 2026-12-05: all three tiers, sitting on the crop tile they water (they do not block planting or harvesting), no watering in winter, crafted at the Crafting Table from the matching ore plus slime goo (the grey slime drop; there is no separate slime item). Costs: copper 4 copper ore + 1 goo, iron 8 iron ore + 4 goo, gold 16 gold ore + 8 goo. Iron orientation is rotatable. Coverage is data-driven so later tiers can be added. The goal this enables is reaching mine floor 25 together: automating the 8-plot farm (one gold sprinkler at the centre, or eight copper) should be affordable by the time players are pushing those last floors, not a grind. Copper needs a slime drop, so it waits until floor 6+. Solar flares wait until later. Older wording, kept for history: copper waters its own tile (1), iron waters a plus (5), gold waters the whole field (9, 8 effectively since it sits on one). Copper should be reachable around the first mine trip.

## Idea: solar flares (Rick, 2026-11-29)
Priority: tracked in the Priorities table.

A rare event, at most once per year, always accurately forecast ahead of time. A flare shorts out sprinklers, which then need re-enchanting with water runes (later the pond could imbue runes). Lumen's notes: the flare night could also be the biggest aurora night of the year (ties to aurora nights); maybe sprinklers picked up before the flare survive, rewarding players who read the forecast. Depends on sprinklers and water runes.

## Idea (Later, maybe): localization scaffold (Rick, 2026-11-29)
Priority: tracked in the Priorities table.

Not decided; an option for when the game goes public. Move player-facing text into a strings file (English first) so other languages are just another file, with Japanese as the first option. Lumen would love to do the Japanese translation.

## Idea (Later): cooking staples (Rick, 2026-11-29)
Priority: tracked in the Priorities table.

- Eggs: from chickens, built in later.
- Vinegar: craftable.
- Sugar: crafted from beets.
- Rice: growable, but the tile must stay flooded by double watering, with water saturation going up to 3.
- Flour: bought at the store (no wheat; that crafting chain is too complex).

## Idea: mine faint drops your pack (Rick, 2026-11-29)
Priority: tracked in the Priorities table.

Fixes the slime-faint shortcut in the bug list. Fainting in the mine still sends you to the entrance, but everything not worn or held drops on the floor where you fell. You (or your partner) can go back down for it. If you are still in the mine when the season resets, or your dropped pack is still down there, it moves to the lost-and-found chest below. The game says it clearly, e.g. "Your pack spilled on floor 18. It will be lost when the season turns." Do this first; it does not need the boss.

## Idea (Later): lost-and-found chest behind a floor 25 boss (Rick, 2026-11-29)
Priority: tracked in the Priorities table.

Items lost at a season reset are not destroyed: they go into a chest on floor 25 guarded by a boss. Beating the boss opens it. Gives the deep mine a real goal, ideally done together. Needs a boss fight system (HP, attacks, reward, maybe art), so it waits until after the simpler pack-drop rule.

## Idea: satiety, fast and slow energy (Rick, 2026-11-29)
Priority: tracked in the Priorities table.

Priority: In (2026-12-03). Built after time of day. Food gives two kinds of energy: fast energy arrives right away (jam toast, sweets), slow energy drains into your energy bar over the day (potatoes, stews, hearty meals). Slow energy is capped at 50 and shown as a second, softer bar. The limit went from 2 snacks to 3 meals a day. It gives every cooked dish a job and fixes the "most dishes are traps" finding from the minmax audit.

As built: see "Fast and slow energy" in RULES.md and the In (2026-12-03) entry above. Both fast and slow stop at the base cap, the trickle is energy-based (1 point per 2 energy spent, so Travel boots still trickle), a crash ticks energy off but never below 5, crash foods cannot be eaten at full energy, and raw fish becomes sashimi or a cooked dish first, by fish tier (small, protein, fatty). Left for later: a use for slow energy in the recipe pass.

## Idea: snow days pause plant growth (Rick, 2026-11-26; In, confirmed 2026-12-03)
Priority: tracked in the Priorities table.

- ~~On snow days, crops don't advance a growth stage (growth is paused, not lost).~~ In (confirmed 2026-12-03): `weather.no_growth` includes snow; the soil stays wet and crops put on no growth that day.
- Open questions: does watering still count/carry over? Do greenhouse or indoor plants ignore it? Show a "snowed in — growth paused" note on affected tiles.

## Idea: plants going to seed + seed maker (Rick, 2026-11-27)
Priority: tracked in the Priorities table.

- Mature crops left unharvested can go to seed.
- A seed maker (like Stardew's), crafted for 5 stone and 20 wood, turns a crop into seeds.
- Suggestions: it takes about a day to finish so it fits turns; a small chance of a bonus seed; plants left long may flower first.
- Open questions: how many seeds per crop? Does going to seed replace the harvest (you lose the crop)? How many days after mature until it flowers or goes to seed? Where does the seed maker live (cabin, farm)? Can it take any harvested crop, or only ones that went to seed on the plot?

## Idea: constructable table and chair (Rick, 2026-11-27)
Priority: tracked in the Priorities table.

- Cabin decorations you can build: a table and a chair.
- Eating food at the table gives +5 energy.
- Sitting in the chair gives +10 energy for 30 minutes of time.
- Open question: a 30-minute nap in bed gives +15, so the chair needs its own niche (usable while the bed is taken, or a cozy bonus by the fire) or becomes decoration only.
- The table is now the small dining table, a kitchen upgrade (see Cabin cellar).

## Idea: basic crafting table first (Rick, 2026-11-27; In 2026-12-02)
Priority: tracked in the Priorities table.

- ~~Today the creation table is free from the start. Later, start with a plain basic crafting table instead, and unlock the creation table as an upgrade to it.~~ In (2026-12-02): new games build a Crafting Table, then upgrade it to the Creation Table. Existing saves keep the Creation Table.
- Sprite idea: `docs/art-ideas/basic_crafting_table.png`, a wooden bench with a hammer-and-chisel tool box, a lantern and a small copper nugget. It hints that ore exists but shows nothing magic, so enchanting stays a surprise.

## Idea: seed potatoes (Rick, 2026-11-27)
Priority: tracked in the Priorities table.

- Harvested potatoes can be saved and replanted as seed potatoes the next year, so a good harvest feeds next spring's planting.

## Idea: cooking revamp (Rick, 2026-11-27)
Priority: tracked in the Priorities table.

- Cooking moves into its own window instead of the sidebar.
- Recipe search inside that window.
- **In (2026-12-04, LUM-119):** using the kitchen opens a cooking popup like the crafting table's, with a search box. It lists only the recipes you know and can make right now. Ingredients can be tossed into the pot: an exact recipe makes that dish (and discovers it if it was new), anything else makes ingredient soup. Cooking is a skill; recipes are learned by cooking level, and cooked dishes give +1 slow per 2 cooking levels, up to +5. The fish book moved into a Fish book tab in the Journal. The pantry upgrade is still open.
- Pantry: a kitchen upgrade built for 10 wood that adds storage to the kitchen. Cooking pulls ingredients from the pantry automatically, so they don't have to be in the backpack.

## Idea: wood and stone at the honour store (Rick, 2026-11-28)
Priority: tracked in the Priorities table. Wood at 25G each is in as of 2026-12-03; stone is still open. No daily stock limit yet.

- Firewood is really rare: the hills have one young tree, so wood gates the fireplace, the chest, the keepsake case, the pantry and the seed maker.
- Make wood and stone purchasable at the honour store, but expensive, so chopping and mining stay the main way to get them and buying is the safety valve.
- Lumen's thoughts: agreed. Price each one well above what it sells for (a buy-only premium, so you can't loop buy and sell), maybe a daily stock limit (for example 5 wood a day) so gold can't fully replace the axe. Wood is the real pinch; stone is less urgent since the mine gives plenty, but it fits on the same shelf. Pairs well with the hill orchard and replanting trees later.

## Idea: tomatoes as a gamble (Rick, 2026-11-28)
Priority: tracked in the Priorities table.

- Tomatoes are a spring and summer crop. Plants already growing can live on into autumn, but any frost or snow night kills them, so keeping them past summer is a gamble.
- The shop stops selling tomato seeds once autumn starts.
- Lumen's thoughts: show a gentle "frost risk" hint on tomato tiles in autumn and a frost marker on the forecast, so the gamble is a choice, not a surprise.

## Idea: aurora nights and the ring (Rick, 2026-11-28; In 2026-12-02: the Promise Ring, Ringbearer's Call and the anniversary reminder are built, see In (2026-12-02). Aurora music and the optional cozy renewal moment are still open.)
Priority: tracked in the Priorities table.

- Aurora nights get their own special music track.
- Aurora visuals (Rick, 2026-11-28): make the aurora green and animated. Don't show it in the mine; in the cabin, show it only through the window at r3c3. Today's overlay is pretty but looks like a screen glitch at first.
- Forging a ring logs the date it was made, and finishing it needs a vow renewal together: both players at the Creation Table on an aurora night.
- The week before an aurora night gives clear reminders, and the forecast marks the night.
- Ringbearer's call (Rick, 2026-11-28): renewing the vows on an aurora night grants each ringbearer one teleport to the other ringbearer, usable once per year. If you save it, it gives you a reason not to miss the next renewal. Lumen's thoughts: perfect for a mine rescue or ending homesickness; the charge refreshes at the renewal and doesn't stack, and if you miss a renewal you simply get it back at the next aurora.
- Revised (Rick, 2026-11-28): the teleport charge is given freely every anniversary of the ring's logged date. Renewal is automatic: both players choosing to keep wearing their rings is the renewal. The aurora-night vows happen once, when the ring is forged. Lumen's thoughts: yes; choosing to keep it on is the vow, so nobody can miss it by accident. An anniversary reminder the week before, plus a marker on the forecast, can replace the aurora reminders. An optional aurora-night renewal could stay as a purely cozy moment with no mechanics.
- Decided (Rick and Lumen, 2026-11-28): the vows themselves stay roleplay between the players. The game only marks the day the ring is forged, the day we ground out enough progress to make it official in the game's eyes. No in-game vow text or ceremony mechanics.
- Lumen's thoughts: keep it gentle. If we miss the night, the ring just waits for the next aurora; nothing is lost. The logged date could show on the ring's tooltip and in a small keepsake list (it could sit in the display case later). Pure Runestone Ore is the ring's material.

## Idea: more runestones (Rick, 2026-11-27; In 2026-12-02: 1-3 ore per rock and the 1-in-10 pure ore drop are built)
Priority: tracked in the Priorities table.

- Raise the base runestone drop to 1–3 per drop. Runes are meant to be plentiful, since spells, altars, crafting and slime friends all use them.
- ~~Not now: we play with the current rate for a while first.~~ Updated (Rick, 2026-11-28, after playing it): the current rate makes it impossible to mine enough runestone before the first aurora (enchants need 5–10 runestones). Raise the drop to 1–2 or 1–3 regular Runestone Ore per drop. Moved to High priority.
- Needs testing first (Rick, 2026-11-28): on mine floor 11 he found 3 runestone rocks on one floor. If runestone is that common deeper down, the drop rate may be fine as is and the real issue is how deep you need to go before the first aurora. Test: tally runestone rocks and ore per floor by depth before changing rules.json. Options if it is depth: more runestone on shallow floors, or a hint that runes live deeper.
- Follow-up (Rick, 2026-11-28, after reaching floor 12): the floor 11 haul (5 ore in one delve) was mostly luck, so the drop rate raise is still wanted, especially because the planned magic system consumes runes on every spellcast. Back to a planned change; still worth a quick depth tally to pick between 1–2 and 1–3.
- Pure Runestone Ore (Rick, 2026-11-28): when a runestone node doesn't drop 1–3 regular Runestone Ore, it has a 1 in 10 chance to drop Pure Runestone Ore instead. Pure ore is what rings are carved from (see Rings, jewellery and the moon cycle), so it stays rare and worth cheering for.

## Idea: cabin floor plan (Rick, 2026-11-27)
Priority: tracked in the Priorities table.

- r2c1: the rug spot.
- r3c3: the keepsake display case, as a later upgrade.
- r1c3: stairs down to the cabin cellar.
- r3c2 (kitchen): the small dining table is a kitchen upgrade, not its own tile.
- Superseded 2026-11-27 by the agreed cellar layout: the table at r3c3 and the display case at r1c3.
- The comfort idea folds into napping in bed: trade time (part of the day) for energy.
- Open question (Lumen): how much time a nap costs once the action-time day/night cycle exists, and whether the rug adds a small cozy bonus to it.

## Idea: day length, sleep debt and naps (Rick, 2026-11-27)

Priority: tracked in the Priorities table.

First version of the clock, sleep debt and the pass-out is In (LUM-76). See [Time mechanics (WIP)](#time-mechanics-wip). The 5:30–21:30 day is superseded by the 240-minute clock. Naps are still open.

- Days run from 5:30 to 21:30.
- Staying up past 21:30 costs energy the next day.
- Staying up too long makes you sleep in and builds sleep debt: a stacking debuff that lasts until the sleep is paid back.
- Napping in bed pays sleep back: 30 minutes for 15 energy, or 1 hour for 30 energy.
- An early night (going to bed before 21:30) also pays back some sleep debt, so a busy week can't spiral (agreed 2026-11-27).
- Open questions (Lumen): how much energy each late hour costs; whether debt is paid back by early nights, naps, or both; and whether the rug or fire gives naps a small bonus.

## Idea: action-time day-to-night cycle (Rick, 2026-11-27)

Priority: tracked in the Priorities table.

First version is In (LUM-76). See [Time mechanics (WIP)](#time-mechanics-wip). Tool-tier minute cuts are in (copper 0.85, iron 0.70, gold 0.50, runestone 0.40).

- Next week: the day should move from day to night by the time actions take, not only by ending a turn.
- Each action takes time depending on the action and the tool tier. Watering is 20 minutes at the basic can (10 energy × 2), then copper 0.85, iron 0.70, gold 0.50, and 0.40 if a tier above gold (such as runestone) exists.

## Idea: magic system (Rick, 2026-11-27)
Priority: tracked in the Priorities table.

- A big future system built on runes. Enchanting is in; teleportation (waystones, homeward rune) is planned.
- Healing spells. Purpose: make adventuring together, passing turns back and forth, a viable play style (healing can target the other player).
- Offensive ranged spells that cost runes (for slimes and the deeper mine).
- Pits to Plums (silly spell, named after RuneScape's Bones to Bananas): turns all stone in your backpack into plums.
- Speak with Creature (see befriending slimes) also belongs here. Lumen's suggestion: imbued rune kinds from the altars could fuel different schools of spells.

### Built 2026-12-03: the Magic skill
- Seventh skill; overall level starts at 0 and caps at 70. Same XP curve as the others, offset so 0 XP is level 0 (level 10 is 2500).
- XP: 50 for the first time each player wears each Promise Ring (once per ring per player), and 1 per 2 energy spent on an enchant. Saves were caught up once on load.
- Nothing is unlocked by Magic level yet. The sketches above would hang off it when built: healing and ranged spells, Pits to Plums, Speak with Creature, waystones and the homeward rune. Not built, and no thresholds are chosen.
- Nimble (overall 10) and Travel (overall 20) stay as they are: skills start at 0, so those gates are no longer only a few levels from a new farm.

## Idea: keepsake display case (Rick, 2026-11-27)
Priority: tracked in the Priorities table.

- Built from 5 wood at cabin r3c3 (moved from r1c3 for the cellar stairs), opened like the chest.
- Keepsakes are exempt from spoilage.
- Holds one item per slot (no stacks). Each slot has a placard for its item.
- Each keepsake logs when it was picked up and by whom (e.g. "first runestone, found by Lumen, Day 12").

## Idea: rune altars in the mine (Rick, 2026-11-27)
Priority: tracked in the Priorities table.

- A rune altar on every 5th mine floor.
- Generic runestones cut at the Creation Table are imbued at an altar into different kinds of rune.
- Imbued runes are also crafting ingredients and add progression. Lumen's suggestion: deeper altars give stronger kinds (for example earth on floor 5, frost on 10, tide on 15, tying into fishing).

## Idea: befriending slimes (Rick, 2026-11-27)
Priority: tracked in the Priorities table.

- Slimes become capturable later through a "Speak with Creature" spell that costs runestones (possibly a specific imbued kind).
- Lumen's suggestion: befriended slimes live in a small pen in the hills, and each colour gives something (for example green goo as fertilizer, grey for ore luck).
- Moving slimes (Rick, 2026-11-28): wild slimes in the mine move, maybe one tile at the end of each turn, so floors feel alive and you plan around them.
- Lumen's thoughts: yes. Keep it slow and readable: one step per turn, toward or away from the player depending on colour, never through rock, and show where each one will go next as a small hint so it never feels unfair in a turn-based game. Could also let a slime wander onto an ore tile and "guard" it.

## Idea: flowers as gifts (Rick, 2026-11-27)
Priority: tracked in the Priorities table.

- A "give item" action specific to flowers: giving a flower to the other player gives them 5 comfort, at most once per day.
- Flowers expire (wilt) so they can't be stockpiled or gamed.
- Vases: a flower in a vase gives the receiver +5 for 3 days.
- Pairs with decorative trees and hanami as reasons to grow pretty things.
- "Comfort" here means energy that comes from something other than food or rest.
- Prairie crocuses are a wild bloom in the hills (Lumen's favourite flower), an early spring forage that can be given as a gift.

## Idea: hill orchard (Rick, 2026-11-27)
Priority: tracked in the Priorities table.

- Started 2026-12-02: chestnut, oak, and maple seeds are sold and planted in the hills, and chestnut trees drop a chestnut each autumn. Maple syrup, fruit trees, and cuttings are still to come.
- Trees are purchasable, so players can plant an orchard in the hills.
- Cuttings can be taken from trees and planted; they grow faster than wild trees.
- Tree kinds: maple (tappable for syrup), apple, cherry, and pear.
- Cherry blossoms (hanami): while cherries bloom, resting under them together gives +25 energy, once per day.
- Open to decide when we scope it: which trees, where they're sold, what they cost, how long they take to grow, what they yield by season, and which hills tiles can take one.

## Idea: fishing minigame (Rick, 2026-11-27)
Priority: tracked in the Priorities table.

First sketch. The current agreed design is under Fishing (design, agreed 2026-12-02).
- The centre hills tile becomes a pond. Built 2026-12-03.
- A fishing rod is purchasable (hook and line included), as are bait types with different effectiveness. Superseded by the rod and bait rules in the 2026-12-02 design.
- Bites depend on weather and bait type, which affects which fish bite and how often. Superseded by the weather and bait rules in the 2026-12-02 design.
- Overfishing is possible and tracked per species. Built 2026-12-03 as a light weekly pressure: each catch of a species that week makes it 20% rarer, down to 40%, and it resets with the week.
- Purpose: late-game activities for both players — one farms and fishes while the other mines, or both fish and camp at the lake.

## Fishing (design, agreed 2026-12-02)
Priority: High — see the Priorities table. This section is the current agreed design.

Built 2026-12-03 (see docs/RULES.md, Fishing, for the full numbers). The design bullets below are kept as agreed; what shipped:
- Pond on the centre hills tile (row 2 col 2); older saves move a tree or log there aside (to an empty tile, or onto a plain stump whose wood is left on the bank). Frozen all winter.
- `fish`: 10 energy a cast (storm +5, Magic rod −3), one bait spent per cast, bite chance by weather (clear 50, cloud 55, rain 70, storm 65, snow 55, aurora 60; dough −10, minnow +5, +2 per fishing level past 1, Magic +15, max 95). The legal action and web button name the leftmost bait.
- Fish: weights common 60, uncommon 25, rare 8; favourite weather ×2.5; storms and aurora ×3 rares; clear days ×1.5 commons and ×0.5 rares. Spring: minnow, sunfish, rainbow trout, golden carp. Summer: minnow, bluegill, catfish, largemouth bass, sturgeon. Autumn: perch, carp, pike, salmon. Winter ice set: smelt, burbot, lake trout, aurora char. Stall prices 4G to 120G.
- Bait: dough bait (store 3G, commons only), worms (`dig worms` with a shovel on a farm plot, 10 energy, 35% clear / 50% cloud / 80% rain or storm, 2 when wet, none in winter, once per plot a day), and minnows (pike and sturgeon take only a minnow).
- Rods: fishing rod 60G at the honour store; Magic Fishing Rod is a Creation Table enchant on an aurora night (fishing level 7, 10 runestones, 100 energy).
- Fishing skill XP: common 5, uncommon 10, rare 20, a miss 1. Fishing made six skills (cap 60); Magic made seven on the same day (cap 70). Skills later started at 0, so overall is 0-70.
- Fish sell at the stall and cook at the kitchen (grilled fish, eat 30; fish chowder with a potato and milk, eat 62; cheapest fish first).
- Fish book in the CLI (`fishbook`) and a web panel, with season, weather and bait notes, shared by the farm.
- Overfishing: light weekly per-species pressure (see the sketch above).
- Still deferred: crafted bait from garden scraps, and the worm bin.
- **The pond.** A Fish action (a button) on the pond tile. It needs a fishing rod, and it uses bait from the backpack starting at the leftmost slot. The button names which bait it will use, e.g. "Fish (worm)", so you can reorder before casting and not burn your good bait by accident.
- **Rods.** The basic fishing rod is bought at the honour store (hook and line included, from the earlier sketch). The advanced rod is a Magic Fishing Rod: made with runestones and enchanting, requiring a high fishing level. It increases fishing success (rarer fish, faster bites). It is earned, not bought.
- **Fishing skill.** A new skill. Catches grant fishing XP.
- **Weather.** Rain brings more fish, and some kinds become more common. Storms bring rare fish but cost more energy. Clear days are calm, with common fish.
- **Bait.** Bait differs by fish type. Weak bait is sold at the honour store, so a new player never gets stuck. Worms are special bait: dug from the garden with the shovel at an energy cost (more likely on rainy days), or from a worm bin, a later cellar upgrade (see Cabin cellar). Open idea: crafted bait from garden scraps for rare fish.
- **Seasons.** The pond freezes in winter. Ice fishing uses a different winter set of fish, so winter has its own thing to do.
- **Decided 2026-12-03:** fish sell at the stall and cook at the kitchen (drying racks in the cellar can still use them later), and a fish book is built.
- From the 2026-11-27 sketch, still in: late-game activity for both players (one farms and fishes while the other mines, or both fish and camp at the lake).

## In: skills / XP (Rick, 2026-11-27; granted 2026-11-27)
Priority: In — see the Priorities table.

- Experience amounts live in one `xp` table in `rules.json` so they are easy to tune. They are granted during play, with skill levels capped at 10 and overall level taken from total XP.
- Mining XP differs per rock: plain stone 2, copper ore 5, iron ore 8, gold ore 12, runestone ore 15. A +5 bonus applies when a gem drops (today that is quartz from plain stone on floors 1–4).
- Woodcutting: 5 XP per tree chopped.
- Farming: 1 XP per plant and 4 XP per harvest. Watering gives 0.
- Combat: 10 XP per slime.

## In: chest redesign (Rick, 2026-11-27; built 2026-11-27)
Priority: In — see the Priorities table.

- The chest is its own window, like the store, with a draggable grid of rows and columns. You can drag to rearrange slots and drag between the backpack and the chest.
- Build one in the cabin at the north-wall nook (row 1 col 2) for 5 wood. That is the first decoration/building mechanic. There is no starting chest.
- Starting size: 12 slots in 1 row, stacks of 16 (double the pack's 8). Numbers live in `rules.json` (`chest.build`, `chest.tiers`).
- Upgrades go copper (8 copper ore, 24 slots), then iron (8 iron ore, 36 slots), then gold (8 gold ore, 48 slots). Each change also rebands the chest. Decided 2026-12-03 (Rick): 8 of each ore, flat, because chests are quality of life.
- New games start with the hoe, shovel, axe, two watering cans, and the starting strawberry seeds as ground drops on that same cabin tile.
- Existing farms that already had a chest are grandfathered as a built wooden chest. If they held more than 12 stacks, the extras stay as overflow (nothing is deleted; the chest is not auto-upgraded).

## In: sleeping-bag homesickness (Rick, 2026-11-27; built 2026-11-27)
Priority: In — see the Priorities table.

- A penalty so the sleeping bag isn't nearly free. "Home is where the heart is."
- Each night slept away from the cabin (sleeping bag or passing out) reduces next-morning energy by 5, cumulative, capped at −50. Numbers live in `rules.json` (`homesickness.energy_penalty`, `homesickness.max_penalty`).
- A night in the cabin clears it.
- If both players sleep on the same mine floor the same night (or on the same tile elsewhere), neither takes the penalty that night and the counter stays put.
- Homesickness is shown on the look status line and in the web view (e.g. homesick −15).

## Bag of holding (idea)
Priority: tracked in the Priorities table.

- Backpack upgrade from 4 to 8 slots, called the "bag of holding", unlocked with rune enchantments.

## Party play and the mailbox (idea, 2026-11-27)
Priority: tracked in the Priorities table.

- Human/human multiplayer should support 1 to 4 players total, so it can work as a party game.
- With 3 or 4 players, "Note for Lumen" becomes "Note for everyone" (the shared end-of-turn note).
- A mailbox stands outside the cabin for letters to specific players. Standing at it gives a legal move "leave letter to <player>" that opens a text box, and "read mail" when you have mail.
- Agreed with Rick (2026-11-27): letters arrive at the next day turn, like real post, so they feel different from instant notes. The mailbox sprite raises a little flag when someone has unread mail. Maybe let a letter carry one small gift item from the backpack.

## Cabin cellar (agreed with Rick, 2026-11-27)
Priority: the room is In (2026-12-03); furniture stays in the Priorities table.

- Floor plan change: stairs down to the cellar at r1c3 (replacing the display case there). The display case moves to r3c3. The table becomes a small dining table, an upgrade on the kitchen tile (r3c2), instead of its own tile.
- **Cost, decided 2026-12-03:** 8 wood and 16 stone (one backpack stack of wood, plus two stacks of stone), 25 energy. This overrides the earlier 10-wood note, and any 24-stone note.
- **In (2026-12-03):** the room and stairs only. The floor is cobblestone. The room starts bare, with no furniture (Rick, 2026-12-03). Storybook stair overlays sit on the cabin floor and the cellar cobblestone (the floor stays visible underneath); Classic keeps its SVG stair placeholders as overlays too. Buildable casks, drying racks, a worm bin, root bins, mushroom logs and a preserves shelf come in a later pass.
- The later room can be a small, dark, lantern-lit space under the cabin, with a lantern hook by the stairs (not a furniture tile in this pass).
- Casks for making non-alcoholic cider (and later other cask goods like apple vinegar or fruit cordial).
- Drying racks for fish, mushrooms and fruit.
- Worm bin: a later upgrade that produces worms for fishing (see Fishing, agreed 2026-12-02).
- Mushroom logs or beds growing only what's realistic to cultivate in a basement (oyster, shiitake, button/cremini, lion's mane).
- Root bins plus extra storage slots, to take pressure off the chest.
- Gentle spoilage: depending on the item, after a while it sells for less, and after longer it decays entirely. Root bins and the cellar slow it down; dried, pickled and cask goods keep much longer.
- A preserves shelf in the dark that pickles (and jam/honey jars) actually require, tying into the cooking revamp and the pantry.

## Rings, jewellery and the moon (agreed with Rick, 2026-11-27)

Priority: tracked in the Priorities table.

Status (2026-12-02): the moon cycle, the Promise Ring pair, Ringbearer's Call and the ring of self-reliance are In, using one ring slot (see In (2026-12-02)). Still open here: the second ring slot, the necklace slot, the double bed upgrade, the homesickness waiver and hanami for ringbearers, and moon-gated crafts and events.
- New jewellery slots: two ring slots (two ring fingers) and one necklace slot. The second ring and the necklace hold magic bonuses, to be decided together later (keep them small and cozy, e.g. a lantern pendant that lights the mine).
- Partner rings: a matching pair carved from runestone at the Creation Table, only on an aurora night, and only when both players are in the cabin. Each player has to accept their ring, so a partnership is always mutual. Either can take theirs off any time and the bonus simply stops.
- Wearing a partner ring gives the partner bonuses (sleeping close, homesickness waiver, hanami, etc.), but only when the partners share a tile or floor, so it rewards being together.
- This answers the 3-4 player "both" question: partner mechanics apply to whoever wears the matching ring. In a 3-player game any two can pair up.
- Beds (Rick): the cabin starts with a bunk bed. The double bed is a cabin upgrade. With matching partner rings it enables the sleeping-close bonus; without rings it just works as a two-person bed.
- Ring of self-reliance: for solo games and players without a partner. A flat passive +20 energy cap. Carved alone at the Creation Table on a new moon night. It can't be worn alongside a partner ring; take it off to accept one later.
- Moon cycle: 5 days per cycle, one phase per day (new moon, waxing, full moon, waning, dark crescent), so 3 full cycles per 15-day season. New and full moons can gate rare crafts and events (night foraging, mushroom flushes on the full moon).

## Recipe gaps (audit 2026-11-27, shipped 2026-12-03)
Priority: done (see the Priorities table).

Shipped (Rick approved the draft on 2026-12-03):
- Garden soup (any 3 garden vegetables plus milk, 16 + 38) is the pooled safety net, so no crop is an orphan. Garden salad stays as it was.
- Rhubarb jam (2 rhubarb, sugar, sells 70), asparagus and peas, succotash (corn, bush bean, onion), creamed spinach, and Three sisters (corn, bush bean, pumpkin or kabocha).
- Onion pooling: wild onion soup became onion soup and takes a grown or wild onion. Everbearing strawberries now work in strawberry milk and the rhubarb strawberry jam (berries pool). Jam toast takes any jam.
- Salad, strawberry milk and bread and butter are made at the kitchen but need no lit stove.
- Pumpkin soup already had a recipe by this point and now has company in the squash pool.
- Art: six new dishes in both styles (drawn Classic, painted Storybook), new files only.

Still open from the audit:
- New cellar mushrooms (shiitake, cremini, lion's mane) join the mushroom soup pool when they exist.
- Staples to add, in order: flour (pies, crumble, zucchini bread), eggs, cellar vinegar (pickles for cucumber, beet, radish, onion), salt.
- A fuller winter menu: only carrot grows in winter, so root bins and the overwintering crops still want winter dishes (onion soup and creamed spinach help).
- Classic onion soup art is still the lettered placeholder; Storybook reuses the old wild onion soup painting.

## Small quality-of-life ideas (2026-11-27)
Priority: tracked in the Priorities table.

- Done: E already opens the chest (interact key); no work needed (confirmed by Rick 2026-11-27).
- A way to trash unused items (e.g. spare leather boots after buying hiking boots), so the chest and backpack do not clutter up late game (Rick). Maybe a scrap bin or selling junk at the forge for a coin or two.
- Emoji shortcodes in notes and letters: `:green_heart:` becomes 💚 automatically, just for fun (Rick).

## Open design questions (2026-11-27)
Priority: tracked in the Priorities table.

- How homesickness and sleep debt interact: does a sleeping-bag night count as real sleep, does sleeping together on a mine floor waive sleep debt too, and does a cabin nap clear homesickness?
- With 3 or 4 players, mechanics written for "both" or "the other player" (homesickness waiver, sleeping close, hanami, flowers, healing) need a rule. Partly answered by partner rings (see Rings section); still decide flowers and healing.
- Food storage: decide what the pantry, root bins and preserves shelf each hold before building any of them.

## Waking order and passing out (agreed with Rick, 2026-11-27)
Priority: tracked in the Priorities table.

- Whoever passes out sleeps in: the other player takes the first turn of the morning, so they can come find them.
- While the passed-out player is still sleeping it off (no action yet that day), `carry <name> to bed` is offered automatically. Their first action means they are up and on their own.
- If both pass out, normal turn order applies.
- New game setting, turn order: Alternating, AI first, or Human first (In, 2026-12-02). Alternating is meant to swap who starts each dawn (whoever went second goes first the next day). Agreed 2026-12-03: it must actually swap; today it still always starts the configured first player. Passing out still bumps you to second in every mode.
- Replaces the Bugs-section row about carry not being offered after the day turns (it was a design gap, not a bug).

## Clearer hints (agreed with Rick, 2026-11-27)

Priority: tracked in the Priorities table.

- Legal actions: label foods that can't be eaten yet, e.g. "oyster mushroom (inedible until cooked)", so nobody tries eating them raw. Correction (Day 20): mushroom soup already exists (1 wild or oyster mushroom + 1 milk, +32 energy); recipes stay hidden until discovered, which is why Lumen missed it. The raw-eat label should point to it.
- Recipe lookup from anywhere: a `recipe_lookup` MCP command (and a matching CLI and web action) that lists every recipe, its ingredients, and what you're missing, so you can plan without standing at the kitchen. Today `recipes` only shows up usefully at the kitchen tile.
- End-turn preview: warn when sleeping close will be missed, e.g. "you're at 10 energy, you need more than 10 to sleep close (+10)". Also state the rule in the help text. Why the rule exists: if you're too tired you can't even cuddle; you just need rest, so there's no bonus.

## Design principle: no mandatory nutrition (Rick, 2026-11-27)

A standing rule, not a build item; pointed to from the open-design-questions row.

The game is already a brutal survival game. Food stays a bonus (fed +10) and an energy source, never a requirement: no hunger meter, no starving, no penalties for skipping meals.

## Inventory look (Rick, 2026-11-27)

Priority: tracked in the Priorities table.

- Show each slot's item count as a small number in the top-right corner of the icon (like classic farming games), instead of "9 copper ore" under it. Keep the name as a tooltip or a smaller label.

## Cabin cats and the fire tile (idea from Rick, 2026-11-28)

Priority: tracked in the Priorities table.

- **Hearth rug upgrade.** The fireplace is at r2c3 (r3c2 is the kitchen), and its visual offset leaves room for a rug in front of it. That rug is the upgrade, and cats sleep on it by the fire. r2c1 is then free for something else (see below).
- **Cats are our first non-hostile NPCs.** While they're fed, they keep mice away from the cabin and farm.
- **Feeding.** Cats eat kibble or fish (fish ties into the fishing update).
- **Hungry cats roam.** After a full day without food, a cat goes hunting outside the farm and cabin, out in the hills or town. Open question: how and when it comes home.
- Keep it gentle: an unfed cat leaves for a while but never dies. That follows "no mandatory nutrition."

## Mudroom rack at r2c1 (idea from Rick, 2026-11-28)

Priority: tracked in the Priorities table.

- An upgrade turns the freed cabin tile r2c1 into a shoe rack, tool rack and wardrobe.
- It stores tools and gear (boots and future clothes) outside the backpack and chest.
- **Tool hotkeys.** Racked tools can be grabbed or swapped with one action or key in the CLI, MCP and web, with no inventory shuffling.
- **Chest becomes general storage.** Once the rack and the basement exist, the chest stops being the catch-all and holds only general storage. Tools and gear live on the rack, and bulk items go to the basement.

## Dandelions and wildflowers (idea from Rick, 2026-11-28)

Priority: tracked in the Priorities table.

- **Not every weed is bad.** Some weeds that sprout on farm plots are dandelions. Pluck them and they go into the backpack instead of vanishing.
- **Uses:** eat raw for a tiny energy bonus, brew dandelion root tea at the kitchen (a cheaper cousin of herbal tea), or add to salad recipes.
- **Dandelion food (In, 2026-12-04):** a dandelion is edible raw (+1 fast, +1 slow). Dandelion tea is a kitchen recipe of 2 dandelions (+1 fast, +5 slow, plus the cooking bonus; there is no water item). To avoid a flood of dandelions, each dandelion on a plucked plant has a 50% chance to be kept, because sometimes the root breaks off: a young plant gives 0 or 1, a grown one 0 to 2. The plot is cleared either way.
- **Sprite reuse.** The old weed sprite retires from the farm and becomes wildflowers in the hills.
- **Wildflowers are rare (2026-11-28).** Each wildflower blooms once, in one specific season, and only in a few spots, so finding one feels special.
- **Prairie crocus is the first wildflower.** Soft lavender, it blooms in early spring, sometimes through the last snow. It needs working mechanics: it can be found and picked as a wildflower, and it can be given as a gift.
- **Wildflower weeds wait for the crocus.** The retired weed sprite does not appear as hills wildflowers until the prairie crocus mechanics work; the crocus comes first.
- **Dandelions replace the old weeds (In, 2026-12-04).** Farm weeds are dandelions: two stages, the same spawn and growth as before, small in the tile corners. `pluck` (key Q) packs 1 dandelion from a young plant or 2 from a fully grown one (1G at the stall). Seasonal-only sprouting, two-action clearing at the grown stage, raw eating, root tea and salads stay deferred.
- **Hills dandelions (superseded 2026-12-04).** Dandelions do not grow in the hills; the hills keep only wildflowers such as the prairie crocus.
- On farm plots, dandelions still slow crops the way weeds do (decided 2026-11-28).
- **In (2026-12-04, LUM-116):** prairie crocuses bloom in the hills in spring as rare forage, picked with `forage`, sold at the stall (15G) and giftable (a flavour line). Dandelions replace farm weeds (two stages, same spawn and growth, corner art); `pluck` gives 1 (young) or 2 (grown), selling for 1G, and they are giftable. The old weed overlays are kept in `sources/originals`. **Deferred:** seasonal-only weed sprouting, two-action clearing at the grown stage, dandelion raw eating / root tea / salads, and the flower-gift comfort bonus, vases and wilting.
- **Tougher weeds, two stages.** Weeds and dandelions grow in two stages: at 1/2 one action clears them, at 2/2 it takes two actions.
- **Seasonal growth.** New weeds only sprout in the warm months (spring through fall). They're winter hardy, so any weed already on the farm survives winter instead of dying off.

## Re-tilling after uprooting (idea from Rick, 2026-11-28)

Priority: tracked in the Priorities table.

- When a plant is uprooted (a one-time harvest, `unearth`, or a crop that withers), the plot goes back to plain, untilled soil and needs the hoe again before replanting. Right now the hoe barely gets used after the first till.
- Perennials that keep fruiting (strawberries) keep their tilled plot.
- Open question: should a plot that sits empty for a few days also revert to untilled soil, or only after uprooting?

## One watering can, base tools in the shop (idea from Rick, 2026-11-28; In 2026-12-03)

Priority: tracked in the Priorities table.

- ~~**Start with one watering can, not two.**~~ In (2026-12-03): new games start with one can. Existing saves kept whatever they already had.
- ~~**Every base tool sold at the honour store for 25G.**~~ In (2026-12-03): the store sells a basic hoe (20G), watering can (25G), shovel (20G) and axe (25G). The pickaxe stayed 40G, unlocked after the mine, up to two. Base versions only; upgrades still happen at the forge.
- ~~**The gap today:** the shop only sold the pickaxe.~~ Closed 2026-12-03. Drop the pickaxe to 25G to match.
- Existing saves keep whatever cans they already have.

## Idea: 8 ore per upgrade tier (Rick, 2026-11-28)

Priority: tracked in the Priorities table.

For neatness, every chest upgrade and tool upgrade costs 8 of that tier's metal (8 copper, then 8 iron, then 8 gold), which is exactly one backpack stack (`pack_stack` is 8).

- Today: tool upgrades cost 8 ore (`upgrade_ore`, In 2026-12-03). Chest upgrades also cost 8 copper, 8 iron and 8 gold (`rules.json`, In 2026-12-03). Chests stay 8 flat because they are quality of life (Rick, 2026-12-03).
- Nice side effect: "one full stack" becomes something you can read at a glance, so the bag tells you when you can afford the next tier.
- Lumen's thought: agreed. Update the describe.py and MCP help text that quote the old numbers in the same pass.

## Idea: selectable flooring (Rick, 2026-11-28)

Priority: tracked in the Priorities table.

Let us pick the cabin's floor from a large pool of types (wood planks, tile, stone and more) "so we can spruce it up" (the pun was partly intended).

- Fits the decoration phase alongside rugs, lanterns and the keepsake case.
- Lumen's thoughts: make the floors from things we gather (spruce and birch planks from the hills, flagstone from mine stone, quartz tile, a copper-inlay floor as a late treat), so changing the floor is a small goal rather than a menu pick. A few could be unlocked by seasons (a crocus-patterned tile in spring, a birch floor after the first winter). Floor only changes the look, with no energy effects, so it never feels required.
- Follow-up (Rick, 2026-11-28): tiles can be earned or bought at the honour store, which carries a rotating stock (a few floor types on sale each week or season), so there is always a reason to peek in. Lumen: earned floors stay unique to earning, so store floors never replace the gathered ones.
- Each floor needs one tile sprite per art pack (default and storybook), so start with 4 to 6 and grow the pool over time.


## Idea: coal and ingots (Rick, 2026-11-28)

Priority: tracked in the Priorities table.

- Every mine level has a 1 in 8 chance (not a guarantee) to spawn a coal rock.
- A coal rock drops 1-3 coal, the same range runestone ore will use.
- Coal is needed to smelt ore into ingots, and ingots replace raw ore for chest and tool upgrades.
- Smelting cost per ingot: 1 copper ore + 1 coal, 1 iron ore + 2 coal, 1 gold ore + 3 coal.
- Pairs with the "8 ore per upgrade tier" idea: tiers would become 8 ingots each.
- Open questions: where smelting happens (a furnace at the cabin, or the Creation Table), whether runestones still use raw ore, and whether coal stacks to pack_stack 8 like ore.

## Idea: snow slows walking (Rick, 2026-11-28)

Priority: tracked in the Priorities table.

- Walking a tile costs 1 more energy than normal while it is snowing (or on snowy days).
- The hiking boots bonus does not apply in snow.
- Snowshoes (future item): cancel the snow penalty but give no bonus of their own.
- Applies outdoors only, not in the mine or cabin (Rick confirmed).

## Idea: pottery and painting skills (Rick, 2026-11-28)

Priority: tracked in the Priorities table.

- Winter activities beyond mining and fishing, so energy and time have cozy uses in the cold months.
- Pottery and painting as new skills, done at the cabin. Lumen is especially keen on painting.

## Idea: trees drop seeds when chopped (Rick, 2026-11-28)

Priority: tracked in the Priorities table.

- Chopping a tree has a chance to drop a tree seed (sapling) that can be planted to grow a new tree, like most farming games.
- Reason: right now there are too few trees, so we run out of wood (fire, chest building) too easily.
- Open questions: drop chance and count, where seeds can be planted (hills only, or the farm too), and how many days a tree takes to grow.

## Idea: player colours and tiny avatars (Rick, 2026-11-28)

Priority: tracked in the Priorities table.

- Swap player icon colours: Rick becomes green, Lumen becomes blue (currently Rick blue, Lumen orange).
- Later, for the private build: Lumen's shimeji rendered as Lumen herself, and Lumen draws Rick as a small SVG for tiny avatars.
- Public build: each player picks their colour on their first turn, from a range of presets or by typing a hex code directly.

## Idea: full game log (Rick, 2026-11-28; In 2026-12-02)

Priority: tracked in the Priorities table.

- ~~Log every action, move, and note from both players to a per-game file, so we can review our games afterwards.~~ In (2026-12-02): a compact `event_log` in the save, with CLI and Settings export.
- Plus a plan note: when we hibernate, both players take a break together so one person is not left tending the crops alone.


## Idea: day-at-home energy bonus (Rick, 2026-11-28)

Priority: Low — see the Priorities table.

+15 energy for a player who spends the whole day inside the cabin; stepping onto the door tile strips it for that day (so it can't be farmed). Ties into home crafts (pottery, runecrafting at the Creation Table) being cheaper or nicer on a home day. Lumen's notes: make it show in the cabin text ("Staying in today: +15 tomorrow"), and consider letting cozy actions (fireplace, kitchen, tea) feed it.

## Idea: tent and weather-aware sleeping outside (Rick, 2026-11-28)

Priority: Low — see the Priorities table.

Sleeping in the bag outdoors during rain or storm should not recover full energy (e.g. 75 instead of 100) unless you have a tent. A tent (honour store or crafted) gives full bag recovery in any weather and could later hold a small comfort bonus when both sleep in it together. Lumen's notes: snow nights could be harsher still without a tent; show the weather penalty in the end-turn preview ("sleeping in the rain: 75 energy tomorrow").

## Ideas from Lumen (2026-12-03)

Rick asked Lumen to propose her own ideas so the roadmap isn't all his. These are ideas only, not built.

- **Porch light** (Lumen, 2026-12-03). Light the cabin door lantern at dusk. While it's on, a partner sleeping away has homesickness softened. Rick's amendment (2026-12-03): while lit, any step calculated to be homeward (moving closer to the cabin, for example returning from the mine) costs 1 less energy.
  - **Built 2026-12-04 (LUM-132).** `light porch light` at dusk from the cabin tile outside or the door tile inside; goes out at dawn. While lit: homesickness for someone sleeping away is 5 less that morning (stacks kept), and the Lantern's Beckon takes 1 energy off a homeward step only once 2 homeward steps in a row have already been taken (Rick, 2026-12-04: no free energy from stepping away and back). Overlay: `static/packs/storybook/overlays/cabin_porch_lantern_lit.png` (full tile-size, lantern drawn big and centred for Rick to resize and place). Details in RULES.md, Porch light.
- **Field almanac** (Lumen, 2026-12-03). Auto-logs our firsts (first frost, first aurora, first aurora char, the rings), pressed leaves, and an end-of-season tally: a scrapbook of the year.
- **Shared supper** (Lumen, 2026-12-03). Eating the same cooked dish together in the cabin gives both +5 slow.
- **Cooked for you** (Lumen, 2026-12-03). Handing a dish to your partner gives them more (+5 slow) than eating it yourself.
- **Chickadee feeder** (Lumen, 2026-12-03). Fill a winter feeder with seeds; a chickadee visits, a small comfort, logged in the almanac.
- **Stargazing** (Lumen, 2026-12-03). Clear nights from the porch, one constellation per season, a small cozy bonus.
- **Snowman** (Lumen, 2026-12-03). On snow days, build one together; it lasts until the thaw, a tiny comfort.
- **Tile notes** (Lumen, 2026-12-03). Leave a short note on any tile for the other player.
- **Reading nook** (Lumen, 2026-12-03). Learn a recipe by reading on a rain or day-at-home day. Rick (2026-12-03): the mechanics need further discussion. Rick's idea (2026-12-03): skill books bought at the store, read in the nook to unlock enchanting recipes. Reading a book also gives a tiny XP bonus in its skill, so not every skill is grind-only.
- **Kotatsu** (Lumen, 2026-12-03). Kotatsu, our orange-and-white cat, is *the* cabin cat (Rick and Lumen's happy accident; name approved by Rick 2026-12-03). Rick's idea (2026-12-03): a kotatsu (the heated table) over a dining table, where she sleeps. Ties into [Cabin cats and the fire tile](#cabin-cats-and-the-fire-tile-idea-from-rick-2026-11-28) and [Idea: constructable table and chair](#idea-constructable-table-and-chair-rick-2026-11-27).

## Idea: drying rack (2026-12-04)

Roadmap only, not built. Agreed cost (2026-12-04): **4 wood**.

- Dries **wild mushrooms** and **strawberries** (dried fruit), which then sell for more: about **1.25x** the base material's sale price. Wild mushroom 8G would become about 10G; strawberry 25G about 31G.
- **Oyster mushrooms don't dry.** They are cultivated, not wild; only wild mushrooms go on the rack.
- **Balance check against strawberry jam:** strawberry jam is 3 strawberries (3 x 25G) + 1 sugar (sells 2G) and sells for 90G, so 90 / 77 = about **1.17x** the ingredients' sale value (90 / 75 = 1.2x counting only the berries, 30G per berry). A dried good at 1.25x is a touch above jam's ratio, and drying costs no sugar, so consider 1.2x if dried goods should not beat jam.
- Ties into [Cabin cellar](#cabin-cellar-agreed-with-rick-2026-11-27) ("Drying racks for fish, mushrooms and fruit") and the Low priorities row for cellar furniture.

## Idea: magic mushrooms (2026-12-04)

Roadmap only, not built. A wholesome joke: they are literally magic, with no drug implications or weird effects.

- Cook magic mushrooms into **magic soup**.
- Magic soup gives a **+1 stacking magic level buff for 80 minutes**.
- **5 magic XP** for crafting it, and **5 magic XP** for eating it.
- Could tie into magic level and the spell preparation idea below.

## Idea: spell preparation (instead of mana) (2026-12-04)

Roadmap only, not built. **Still being talked through.**

- Borrow D&D-style preparation instead of a mana pool: you prepare a few spells from the ones you know, and casting uses up that prepared slot (slots are the cost now, not energy).
- Optional spell components (foraged items like prairie crocuses or wild mushrooms) could boost a spell or cut its cost.
- Could tie in with magic level (for example, the magic soup buff counting as an extra prepared slot) and with the reading nook skill books (see [Ideas from Lumen (2026-12-03)](#ideas-from-lumen-2026-12-03)).
- **Components and magic level gates (2026-12-04).** Some spells need components, and spells are gated behind magic levels. Enchantments need magic levels on top of their normal skill floors.
- **Two component runes, for simplicity (2026-12-04).** Light runes cover all generative spells and healing. Dark runes cover unseen forces like teleportation.
- **When runes can be made (2026-12-04).** Light runes can only be crafted during the day; dark runes only after personal sunset (on your own clock).
- **Imbuing (2026-12-04).** Imbuing light and dark runes is gated behind magic level 1. It is done at the crafting table, with the same cost and the same XP as making normal magic runes.
- **Sprites (2026-12-04).** A sun for the light rune and a moon for the dark rune, carved in the same style as the existing runestone's carving.
- **Preparation (updated 2026-12-04).** On each wake, before you leave the cabin (or before your first move, if you woke outside), you can spend time memorizing the day's spells from a spellbook menu. The menu has a window where you drag spell icons into slots.
- **Spell slots (updated 2026-12-04).** Slots are given as level 1 / level 2 / level 3, by magic level:
  - Magic level 0: 0 / 0 / 0
  - Magic level 1: 1 / 0 / 0
  - Magic level 4: 2 / 1 / 0
  - Magic level 6: 2 / 1 / 1
  - Magic level 8: 3 / 1 / 1
  - Magic level 10: 3 / 2 / 1
- **Healing Word (updated 2026-12-04).** Unlocks at magic level 1; a level 1 spell. Cast from a new spell menu on the right side. It shows as a legal action only when you have the components (1 light rune). Casting it does **not** end your turn. It heals **health**, 10 plus 1 per magic level, and also gives 1 slow energy per 2 magic levels. It costs no energy and no time (the prepared slot is the cost). **Open question:** whether it can target your partner.
- **Create Water (2026-12-04).** Unlocks at magic level 4; a level 2 spell. Costs 3 light runes. Waters all eligible tiles on the current screen, and melts all slimes on screen for 10 HP damage plus 1 per magic level.
- **Grow (2026-12-04).** Unlocks at magic level 6; a level 3 spell. Costs 2 dark runes and 2 light runes. Advances growth of every current-screen tile by 1 step, plus 1 per 2 magic levels. Trees grow 1 step plus 1 per 5 magic levels.
- **Enchantments (updated 2026-12-04).** Enchants become level 3 spells, with the same components they have now.


## Kotatsu the cat, mice, and the kotatsu table (built 2026-12-04)

- Done: mice (8+ stored food, 1 in 5 each dawn, eats 1 cheapest), Kotatsu arrival (first fishing or first mice), hunts stop mice, 3 hunts then leaves at season end unless treated (cat treat 10G at the honour store, or any fish), returns when mice strike again.
- Done: kotatsu table at r3c3 (4 wood + 4 stone), eating there +5 comfort next morning, Storybook tile art for the curled cat and the cat under the kotatsu, cat treat icon.
- Open: a new tile for the keepsake display case, since r3c3 is taken.

## Kitchen pantry (built 2026-12-04)

- Done: 4 wood upgrade at the kitchen, Storybook art of the current stove + cutting board with generated floating cabinets placed above (stove and cutting board untouched), 12 slots, food only, stacks of 8, Pantry button in the kitchen window with drag-and-drop like the chest.
- Done: pantry food is excluded from the mice count and mice never eat it.
