# Lantern Farm rulebook

Numbers come from `rules.json`; if they change, update this file.

This is the plain-language rulebook for Rick and Lumen. It describes how the game works today. Planned work belongs in [ROADMAP.md](ROADMAP.md). Open bugs live in the Bugs section of [ROADMAP.md](ROADMAP.md#bugs).

A new farm starts on day 1 of spring, with 80G and two June-bearing strawberry seeds. Both players begin in the cabin, on the starting player's turn, at 100 energy and 100 HP.

---

## Turns and day turning

Two players share one farm and take turns. You can only act on your turn.

**End turn** marks you ready for the night. If the other player is already ready, the day turns: evening growth happens, then a new day dawns, and it becomes the starting player's turn again. If they are not ready yet, the turn passes to them and you stay where you are. A player who has already ended can still take the turn back if the other player **passes**.

**Pass** hands the turn to the other player without ending your day. You can keep acting later.

Ending or passing your turn away from the cabin is a silent request to be carried home, unless you are carrying a sleeping bag (the bag is treated as a plan to sleep where you stand). To carry someone, stand on the same tile and carry them to bed. The walk home costs double the usual travel energy, including the climb out if they are in the mine. They are tucked into the cabin bed for free once you reach the door. A carried player still counts as having slept in the cabin.

`go cabin` does not work from inside the mine. Climb out first.

---

## Energy costs

Base energy to wake in the cabin is 100. Comfort bonuses can raise that (see Sleep). Most work spends energy from that pool.

| Action | Energy |
|---|---|
| Step (farm, hills, mine, or town; diagonals count) | 5 (see Movement) |
| Walk inside the cabin | 0 |
| Till, water, chop, or break rock | 10 at a basic tool; 8 copper, 6 iron, 4 gold |
| Plant | 10 |
| Pluck a weed, forage, fertilize, apply herbicide, unearth a farm plot, strike a slime, craft, forge, fuel the fireplace or stove, craft a runestone, craft a sprinkler, place or pick up a sprinkler | 5 |
| Unearth a hills stump or mushroom log | 20 |
| Enter the mine, climb down, or climb up | 5 |
| Build the chest | 25 |
| Upgrade the chest | 5 |
| Rest at a mine lantern | 0 (restores 25; see The mine) |
| Enchant (Improved Yield or axe Yield) | 50 |
| Enchant (Superior Yield or Nimble) | 100 |
| Enchant (Travel) | 100 |
| Harvest, buy, sell (overnight stall), take, drop, give, wear, remove, eat, drink, end turn | 0 |
| Sell now at the stall | 50 |
| Fish (one cast at the pond) | 10; 15 in a storm; 3 less with the Magic Fishing Rod |
| Dig worms (a farm plot, with a shovel) | 10 |
| Enchant (Magic Fishing Rod) | 100 |

Planting always costs 10. Only till, water, chop, and breaking rock get cheaper as the matching tool is upgraded at the forge.

A gold hoe also tills one neighbouring farm plot, if there is one that needs it. A gold watering can also waters one neighbouring plot that is still dry. A gold axe also chops one neighbouring grown tree, if your pack has room for the wood.

If an action costs more energy than you have, it does not happen.

---

## Fast and slow energy

Every food gives **fast energy**, **slow energy**, or both, and a few sugary foods also bring a **crash**. The Eat button and the recipe book show the split (for example `+22 fast, +34 slow`, or `+32 fast, crash -12`).

- **Fast energy** refills your energy at once, up to your base cap: 100, or 120 with a Ring of Self-Reliance (less any sleep debt). Eating never raises you past that cap, and it never fills up into a morning comfort bonus.
- **Slow energy** is banked in a second, softer bar (up to 50, shown as `slow n/50`). It trickles into your energy as you work: every 2 energy you spend moves 1 point from the bar into your energy. Walking counts like any other action, and Travel boots too, because walking still costs energy even though it takes 0 minutes. Slow energy also stops at the base cap: points that would not fit wait in the bar, and they never top you up into a comfort bonus above the cap.
- **Crash** is slow energy taken away. It first pays off against any slow energy you hold; what is left shows as `sugar crash -n` (never below -20). While you are in a crash, each point it pays off takes 1 energy off your bar as you work. A sugar crash never takes your energy below 5: crash ticks stop at 5, and if you are already below 5 from normal work the crash does not lower you further (the point is still used up).
- **Eating at full energy.** At full energy (at or above your base cap: 100, or 120 with the ring) any food with a crash cannot be eaten, and is refused with a message. Food with no slow energy cannot be eaten either, since it would do nothing. Food with slow energy and no crash can still be eaten at full to bank it, until the slow bar is full.
- **Dawn.** Leftover slow energy and any crash clear when the day turns.
- **Meals.** You can eat 3 meals a day (`Meals eaten today: n/3`). HP is healed by the food's total (fast + slow), and the Fed bonus counts that total too.
- **Raw fish** is not eaten raw; make sashimi (or cook it) at the kitchen first (see Cooking).

---

## Movement

Leather boots (your starting pair) cost 5 energy per step everywhere except inside the cabin, which is always free.

Hiking boots (50G at the honour store) cost 4 per step in the hills and the mine, and 5 on the farm and in town. Cabin walking stays free.

A Nimble enchant on the boots you are wearing subtracts 1 from each paid step. It does not change the free cabin walk.

A Travel enchant (overall level 20) replaces Nimble. It keeps that 1-energy discount and makes walking take no time (0 minutes a tile). Walking still costs energy. Worn boots with this enchant are shown as Travel Boots.

`move to <row> <col>` follows the shortest path, including diagonals, and charges each step.

---

## Sleep, passing out, and HP

Everyone has 100 HP. Energy and HP are separate.

**Sleeping in the cabin.** Ending your turn anywhere inside the cabin is cabin sleep. You wake at the bed. Energy starts at 100 (less any sleep debt, see Time of day), plus any comfort bonuses from last night, and HP fills to 100. A night in the cabin also clears homesickness.

Comfort bonuses only apply to a night spent in the cabin, and they stack:

| Bonus | Extra energy next morning | How you earn it |
|---|---|---|
| Fire | +10 | Fuel the fireplace (stand at it, 5 energy, 1 wood in the backpack) |
| Fed | +10 | Eat at least 10 energy worth of food that day, counting fast plus slow (two small snacks, or one heartier one) |
| Tea | +10 | Drink one herbal tea that day (`drink herbal tea`). One cup per player per day. |
| Sleeping close | +10 | Both of you wear a Promise Ring from the same forging (see Rings below), sleep in the double bed (not the singles), and anyone who was not carried home still has more than 10 energy. A player who was carried home is tucked into the bed and still qualifies. Being elsewhere in the cabin is still cabin sleep (fire, fed, tea) but not sleeping close. Without the rings, or with only single beds, there is no bonus. |

The morning cap can reach 140 (100 + 10 + 10 + 10 + 10). The fireplace and the stove both go out at dawn. Wood is spent when you fuel them, not at dawn. The stove is for cooking, not for the fire bonus.

**Sleeping bag.** The honour store sells a sleeping bag for 120G. If it is in your backpack and you end the turn outside the cabin, you sleep in it: same spot (including a mine floor), your energy cap less any sleep debt, no comfort bonuses. HP is restored up to 50, and already-higher HP is left alone. A season change still evicts everyone in the mine to the hills entrance, bag or not, unless you collapsed from 24 hours awake or a sleep debt of 100 (that night you stay on the mine floor you fell on; see Time of day).

**Passing out.** End the turn away from the cabin without a sleeping bag, and you pass out where you fell, waking with 50 energy. HP is unchanged. Passing out in the mine wakes at the hills mine entrance with 50 energy (pack kept), unless you had a sleeping bag and the season did not change.

**Mid-day faint.** If HP reaches 0 (usually from a slime), you faint immediately, wake at the hills mine entrance with 25 energy, and HP is restored only up to 50. The pack is kept.

---

## Time of day, night, and sleep debt

First version (LUM-76). Every number is in `rules.json` under `time`.

**Your clock.** Each player has their own clock. A day is 240 game minutes, shown as a 24-hour clock (one game minute is 6 real minutes, so minute 60 is 06:00 and minute 120 is 12:00). You can stay up past minute 240: those extra minutes are already on the next morning's clock (minute 260 is 02:00), and that stretch of morning is gone. Both of you still end the day together: it turns when you have both ended your turn or passed out. Each of you can wake at a different time the next day.

**Actions cost minutes.** Most actions take 2 game minutes per energy (`time.minutes_per_energy` in `rules.json`). Walking is gentler: 1 minute per energy (`walk_minutes_per_energy`), so one tile costs 5 energy and 5 minutes, and it is not doubled at night (`walk_night_double` is false). Picking items up off the ground costs 1 energy and 1 minute (`pickup_minutes_per_energy`), also not doubled at night (`pickup_night_double` is false). Taking from the chest or stall stays free. Free actions (eating, looking, ending your turn) cost no minutes. Other outdoor actions at night still take double the minutes (4 minutes per energy). 120 energy of ordinary work fills a 240-minute day; summer daylight is about 80 energy of that work and winter about 43, so time is the gentle limit, and a better tool also takes less time (`time.tool_minute_factors`): copper 0.85, iron 0.70, gold 0.50, and 0.40 if a tier above gold (such as runestone) exists. The factor applies to the minutes the action would otherwise take (including from that tool's lower energy cost); walking is not affected by the tool factor. A Travel enchant sets `move_minutes_factor` to 0, so walking takes 0 minutes (the clock does not move) while the step still costs energy; labels then read `0 min`. Legal action labels (and the matching web buttons) show each action's materials, energy, time, gold, and other costs clearly, including the night-doubled value and any tool-tier cut when they apply, and the same style is used for enchants, ring carving, forging, building, and upgrades.

**Daylight.** Every season is centred on midday (minute 120).

| Season | Sunrise | Sunset |
|---|---|---|
| Spring | 06:00 | 18:00 |
| Summer | 04:00 | 20:00 |
| Autumn | 06:00 | 18:00 |
| Winter | 07:42 | 16:18 |

**Night.** Outdoor actions between sunset and sunrise take double the minutes (energy stays the same). Outdoors is the farm, the hills and the town. The cabin and the mine are indoors, so there is no penalty. A carried lantern will later remove it (not built yet).

**Sleep.** You need 80 minutes of sleep. Your sleep is the longer of: the minutes from when you go to bed until the next sunrise, and 80 minutes minus any time you have been awake past 16 hours (160 minutes). Turning in early still sleeps through to sunrise. A late wake (for example after a 12-hour pass-out) can sleep in past sunrise to get those 80 minutes, unless 16 hours awake has already cut them. Minutes that fall between sunrise and sunset count only half (`time.day_sleep_factor` 0.5) toward the 80 you need and toward clearing debt; minutes after sunset and before sunrise count fully. Drinking herbal tea that day makes daytime minutes count fully (`time.tea_negates_day_sleep_penalty`), wherever you sleep (cabin or sleeping bag), and you still get the +10 cabin bonus if you sleep in the cabin. The clock still advances by the wall-clock minutes you slept, so you wake at the same time. Every full 10 minutes short of 80 effective minutes costs 5 max energy next day (`time.sleep_debt_per_10`). Less than 10 minutes short costs nothing and changes nothing. The penalty is sleep debt: it stacks night after night. To clear it you need extra effective minutes past 80, at 5 minutes per 10 debt (`time.debt_repay_minutes_per_10`); a night of exactly 80 does not wipe leftover debt. Debt lowers your energy cap, so Promise Rings, the Ring of Self-Reliance and cabin comforts all sit on top of the lowered cap.

**Sixteen hours awake.** After you have been up for 160 minutes, each further minute awake is subtracted from the 80 minutes of rest you can still get. If you woke at sunrise, that cut is the same size as the shrinking window until the next sunrise, so it is not counted twice. `look` and the page warn you once you are past 16 hours.

**Twenty-four hours awake.** If you stay up for 240 minutes since you last woke, you pass out where you stand. Your turn ends. `look` then says "up longer than 24 hours" instead of "past midnight". You are out for 12 hours, then you wake at the next sunrise after those 12 hours, where you fell (rolled onto the new day's clock), at half energy (50). A sleeping bag does not change this, and a mine collapse stays on that mine floor tile even if the season changes. No comfort bonuses. Homesickness applies as a normal night away. The whole window is scored like any other sleep, so daylight counts half, and extra effective minutes past 80 can repay debt.

**Sleep debt of 100 or more.** After a night's sleep, if debt reaches 100 you also pass out for 12 hours, then wake at the next sunrise after those 12 hours, where you fell, at half energy (50). No comfort bonuses. Homesickness applies as a normal night away. The long rest is scored like any other sleep (daytime half, extra past 80 repays debt).

**Preview.** `look` and the web page show the time (and "past midnight" if you have stayed up, or "up longer than 24 hours" once you have been awake a full day), sunrise and sunset, how long you have been awake, your sleep debt, how much sleep you would get if you ended your turn now and what it would cost, and how soon you would pass out if you kept going. The Notes at the end of `look` spell out these time and sleep rules.

---

## Homesickness

The first night spent away from the cabin (sleeping bag or passing out) is free. From the second night away in a row, you lose 5 energy the next morning, then 10 on the third night, and so on. It is capped at −50. A night in the cabin clears the stacks.

The penalty is subtracted after your wake energy is set, so a sleeping-bag night away wakes you at 100 on the first night, then 95, then 90, and so on. A night that is saved by home-is-where-the-heart-is does not count as a night away.

**Home is where the heart is.** If both of you sleep away from the cabin on the same mine floor (even on different tiles), or on the exact same tile elsewhere, neither of you takes the penalty that night, and homesickness clears (the same as a night in the cabin).

## Porch light (LUM-132)

- **Lighting it.** At dusk (from sunset on your own clock) stand at the cabin door, either on the cabin tile outside or on the door tile inside the cabin, and `light porch light` (free; also `light lantern`). It goes out at dawn. `put out porch light` puts it out earlier.
- **Homesickness.** While the porch lantern is lit, someone sleeping away loses 5 less energy to homesickness the next morning (never below 0). The homesickness stacks themselves are kept.
- **The Lantern's Beckon.** While it is lit, a step that ends closer to the cabin costs 1 less energy, but only once you have already taken 2 homeward steps in a row. So the discount starts on the 3rd consecutive homeward step. A step that is not homeward, or any other action (foraging, mining, resting...), starts the count again. Stepping one tile away and back, or two away and two back, earns nothing.
- **What counts as homeward.** "Closer to the cabin" is measured in fewest steps across areas: tiles in 8 directions, the cabin-tile crossings to the hills and town, the mine entrance, and climbing up one mine floor. The cabin interior, the cellar, and the cabin tile outside are home (distance 0). Steps inside home are not homeward.
- **Minutes.** Walking is 5 minutes a tile either way; a 1-energy discount on a single step does not change the minutes, but several discounted steps in one walk can.
- Settings: `rules.json` `porch_light` (`homesickness_relief` 5, `beckon_discount` 1, `beckon_after_steps` 2). Art: `static/packs/storybook/overlays/cabin_porch_lantern_lit.png`, a full tile-size transparent overlay drawn on the cabin tile while lit.

---

## Weather and forecast

Each season has its own mix of weather. Rain, storms, and snow are wet: at dawn they water every farm plot. Snow also pauses growth that day — the soil stays wet, there is no drought, and empty tilled plots stay open, but crops put on no growth, even if you hand-water them. Dormant plants are unaffected. Sun, cloud, and aurora leave the soil as you left it.

Odds out of 100:

| Season | Sun | Cloud | Rain | Storm | Snow | Aurora |
|---|---|---|---|---|---|---|
| Spring | 25 | 20 | 50 | 5 | 0 | 0 |
| Summer | 55 | 15 | 10 | 20 | 0 | 0 |
| Autumn | 26 | 28 | 30 | 10 | 4 | 2 |
| Winter | 20 | 20 | 8 | 0 | 50 | 2 |

The 7-day forecast is made fresh each morning. Tomorrow is right 90% of the time. That chance falls in a straight line to 50% on day 7. Misses are expected; they are not a bug.

Every winter has one guaranteed aurora night. Its day is picked from the weather seed and the winter's first day, so it is stable across reloads (a save that was already part-way through a winter when this was added stamps `aurora_from` and picks the night from the next day on, so past days never change); the weather table above still applies to every other day, so a winter can have more than one. The setting is `weather.guaranteed_aurora` in `rules.json` (a list of seasons, default `["winter"]`). The forecast shows the guaranteed night ahead of time, drawn with an aurora icon in the forecast strip and the top bar.

Aurora nights are always forecast accurately, and they never appear as a mistaken forecast for some other day. An aurora is a clear night, made for work at the Creation Table.

On a snow day, and again on the first dawn of winter, frost hits annuals that are not frost-hardy. A ripe plant becomes frost-bitten and can be harvested once. A whole-plant (single-harvest) crop leaves the plot clear, the same as a normal harvest; a regrowing or perennial plant is then spent and must be cleared. An unripe plant withers. Perennials and frost-hardy crops are safe. Frost-hardy crops are turnip, radish, carrot, beet, and kabocha. Pumpkin is not frost-hardy.

---

## Crops and growth

The farm is a 3×3 grid. The top-right tile (row 1, column 3) is the cabin. The other eight tiles are plots. You can only till, plant, water, harvest, pluck, fertilize, apply herbicide, or unearth the plot you are standing on. Sprinklers are also placed, rotated, or picked up on the plot you are standing on.

A crop puts on growth in the evening only if it was watered (or rained or snowed on) that day, and only if the weather does not pause growth. Growth fills a 0–100 bar. You can harvest a little early, once growth reaches the crop's threshold (70 for most crops, 75 for carrot, 60 for kabocha and pumpkin). A healthier, more fully grown plant is more likely to give the high end of its yield range. A legal harvest is always at least 1.

Watered plants gain a little health. Dry plants lose health. After a long drought, a plant that is already struggling can wither (six dry days and health at 20 or below, or health at 0). Annuals left out of season also suffer, and they wither after three off-season evenings. Weeds never kill a crop on their own.

**Weeds.** At dawn, 1 or 2 new weeds sprout on tilled or planted plots. Pluck one the same day (5 energy) or, at the next dawn, the plot grows weedy: growth is halved and the plant loses more health. Plucking clears both the weed and the weedy state.

**Till hold.** An empty tilled plot stays open for 5 days. Watering it, or a wet dawn, resets that timer.

**Fertilizer.** The honour store sells three bags in spring and summer: general (15G), yield-boost (25G), and growth-boost (20G). Feed a plot with `fertilize` while the bag is in your backpack. One bag per plot per season. General gives a small harvest bump, and +10 health when you apply it to a living plant. Yield-boost gives a stronger harvest bump. The bump counts even on a healthy, fully ripe plant: a perfect crop with yield-boost always rolls its best yield, and general fertilizer improves the odds of it. Growth-boost makes a watered plant put on growth faster (one and a half times the usual step).

**Herbicide.** The honour store sells herbicide for 20G in the same Fertilizer section, spring and summer only. `herbicide` treats a plot so dandelions and weeds will not sprout there for the rest of the current season. Existing weeds still age. One bag per plot per season, 5 energy.

**Sprinklers.** Crafted at the Crafting Table (it does not have to be upgraded to a Creation Table): copper (4 copper ore and 1 slime goo) waters its own plot each morning; iron (8 iron ore and 4 goo) waters a 3-tile line through itself (`rotate sprinkler` is free and swaps east-west or north-south); gold (16 gold ore and 8 goo) waters the 3×3 centred on itself. They sit on the crop tile and do not block tilling, planting, or harvesting. Place or pick up costs 5 energy. They do not water in winter. `goo` is the grey slime drop; `slime` is an alias for it.

**Runners.** June-bearing and everbearing strawberries may send a runner into an orthogonally adjacent tilled, empty plot. Each plant has a 10% chance each active day, at most once per plant per season.

**Perennials.**

- June-bearing strawberries take 7 watered days to establish, do not fruit until the spring after their first winter, then fruit every 7 watered days through spring into the first 5 days of summer. They rest in autumn and winter (no water needed, no wither), live 8 seasons (about two years), and may send runners. A berry sells for 25G and snacks for +30.
- Everbearing starters settle in 4 watered days and fruit in the planting year, every 7 days from spring through summer into the first 5 days of autumn, then rest only in winter. They live 8 seasons and send runners the same way. A berry sells for 18G and snacks for +20.
- Rhubarb and asparagus crowns settle in 10 watered days, fruit after their first winter, in spring, then again every 6 days (rhubarb) or 5 days (asparagus) while in season. Rhubarb lives 12 seasons; asparagus lives 16. Rhubarb is not eaten raw. Asparagus snacks for +10.

Regrowing crops (peas, beans, cucumbers, and the like) reset after a harvest and fruit again in the listed regrow days, if they are still in season.

---

## Seasons

Each season is 15 days. A year is 60 days.

| Season | Days |
|---|---|
| Spring | 1–15 |
| Summer | 16–30 |
| Autumn | 31–45 |
| Winter | 46–60 |

Winter starts on day 46.

---

## Shop, stall, and prices

Walk east from the cabin to town. You arrive at row 1, column 1. The market stall is row 1, column 2. The honour store is row 2, column 1. The forge is row 2, column 3.

Buy at the honour store, standing on that tile. Coins come straight from the purse. Sell at the stall: drop goods there and they sell overnight when the day ends, or `sell now` for 50 energy. The stall buys foraged goods (wild onion 8G, wild berry 10G, wild mushroom 8G, oyster mushroom 6G, chestnut 8G; LUM-123, 2026-12-03), but not cooked meals other than jam. Leftover unsellable goods stay in the stall.

The shop sells a seed when the days left in this season, plus the following consecutive growing seasons, are enough for that crop to finish (planting today still gets tonight's growth). Perennial starters and crowns use a fixed shop-season list instead of that window: everbearing starters in spring and summer, rhubarb and asparagus crowns in spring. Staples, the sleeping bag, hiking boots, basic tools (hoe 20G, watering can 25G, shovel 20G, axe 25G), and the fishing rod (60G) are year-round. Fertilizer is spring and summer only. A pickaxe (40G) appears after someone finds the mine entrance, and the farm may have up to two.

Annual shop windows today (day of the season, inclusive):

| Crop | Grow days | Buy | Sell | Eat (fast + slow) | Yield | Grows in | Shop window |
|---|---|---|---|---|---|---|---|
| June-bearing strawberry | 7, then every 7 | 15G | 25G | 22 fast, crash 8 | 1–3 | Spring, summer | Spring; summer days 1–9 |
| Everbearing strawberry | 4, then every 7 | 40G | 18G | 16 fast, crash 6 | 1–3 | Spring, summer, autumn | Any day of spring or summer |
| Turnip | 9 | 8G | 22G | 4 fast + 8 slow | 1–2 | Spring, autumn | Spring and autumn, days 1–7 |
| Radish | 4 | 6G | 14G | 4 fast + 4 slow | 1–3 | Spring, autumn | Spring and autumn, days 1–12 |
| Lettuce | 7 | 7G | 18G | 6 fast + 2 slow | 1–2 | Spring, summer, autumn | Spring, summer; autumn days 1–9 |
| Spinach | 6 | 7G | 16G | 4 fast + 4 slow | 1–2 | Spring, summer, autumn | Spring, summer; autumn days 1–10 |
| Pea | 10, then every 4 | 12G | 15G | 3 fast + 5 slow | 1–3 | Spring, summer | Spring; summer days 1–6 |
| Carrot | 12 | 12G | 32G | 3 fast + 7 slow | 1–2 | All year | All year |
| Beet | 11 | 10G | 24G | 4 fast + 8 slow | 1–2 | Spring, summer, autumn | Spring, summer; autumn days 1–5 |
| Potato | 14 | 14G | 20G | 2 fast + 10 slow | 2–3 | Spring, summer | Spring; summer days 1–2 |
| Bush bean | 10, then every 4 | 11G | 16G | 3 fast + 5 slow | 1–3 | Spring, summer | Spring; summer days 1–6 |
| Cucumber | 11, then every 3 | 13G | 20G | 7 fast + 3 slow | 1–2 | Spring, summer | Spring; summer days 1–5 |
| Zucchini | 9, then every 3 | 13G | 18G | 4 fast + 8 slow | 1–2 | Spring, summer | Spring; summer days 1–7 |
| Tomato | 14, then every 4 | 16G | 22G | 6 fast + 6 slow | 1–3 | Spring, summer, autumn | Spring and summer only |
| Kabocha | 30 | 20G | 50G | 6 fast + 19 slow | 1–2 | Spring, summer, autumn | Spring; summer day 1 only |
| Pumpkin | 33 | 18G | 45G | 5 fast + 15 slow | 1–2 | Spring, summer, autumn | Spring days 1–13 |
| Corn | 28 | 14G | 24G | 4 fast + 10 slow | 1–2 | Spring, summer, autumn | Spring; summer days 1–3 |
| Onion | 31 | 9G | 20G | 3 fast + 5 slow | 1–2 | Spring, summer, autumn | Spring only |
| Rhubarb crown | 10 to settle, then every 6 | 25G | 28G | — | 1–3 | Spring, summer | Any day of spring |
| Asparagus crown | 10 to settle, then every 5 | 30G | 32G | 4 fast + 6 slow | 1–3 | Spring, summer | Any day of spring |

Tomato seeds are not sold in autumn: a frost-tender tomato planted then would be killed by the first snow. Tomatoes planted in spring or summer still ripen into early autumn.

**Staples, year-round:**

| Item | Buy | Sell | Eat (fast + slow) |
|---|---|---|---|
| Bread | 8G | 4G | 4 fast + 1 slow (a loaf splits; a half-loaf gives the same and is not sold) |
| Butter | 10G | 5G | 5 fast + 1 slow |
| Milk | 8G | 4G | 3 fast + 5 slow |
| Sugar | 5G | 2G | — |
| Herbal tea | 15G | 7G | drink for the +10 morning bonus |
| Dough bait | 3G | 1G | — (fishing bait; commons only) |

**Materials the stall will buy:** wood 4G (chestnut, oak and maple wood too, 4G each), stone 1G, copper ore 8G, iron ore 12G, gold ore 20G, quartz 6G, runestone ore 15G, pure runestone ore 150G, a finished runestone 20G, slime goo 8G. Unused seeds sell back for half their shop price, rounded down. Fish sell at the stall too (see Fishing).

You may eat up to three meals a day (the look line shows Meals eaten today: n/3), from the backpack. Eating spends the item instead of selling it. See Fast and slow energy for what food gives.

---

## Chest and backpack

Each player has a 4-slot backpack. Ordinary items stack to 8 in the pack. Tools, clothes, boots, and a sleeping bag each take their own pack slot (stack of 1). Harvest goes into the backpack.

There is no starting chest. The hoe, shovel, axe, one watering can, and the starting strawberry seeds begin on the cabin floor at row 1, column 2. Stand there and `build chest` for 8 wood (25 energy). A wooden chest has 12 slots, in one row of 12, with stacks of 16.

Upgrade the chest at the chest tile (5 energy), paying ore from the backpack or chest:

| Tier | Ore cost | Slots |
|---|---|---|
| Wood (built) | 8 wood to build | 12 (1×12) |
| Copper | 8 copper ore | 24 (2×12) |
| Iron | 8 iron ore | 36 (3×12) |
| Gold | 8 gold ore | 48 (4×12) |

`take` and `drop` at the chest move stacks between the backpack and the chest (free). Anywhere else except the stall, `drop` leaves items on the tile (free), and `take` or `pick up` retrieves them for 1 energy and 1 minute (`action_energy.take_ground`; the minute is not doubled at night). Taking unsold goods back from the stall stays free. When two of the same tool are different forge tiers, name the tier: `drop watering can (copper) 1` or `take copper watering can`. An unqualified `take watering can all` or `drop watering can 1` is refused if more than one tier is there. `give <item> <n> to <player>` hands items to the other player when you share a tile (free); it is not a legal action if their backpack is full or cannot hold that quantity, and you cannot give to yourself. Items left in the mine disappear when the mine resets. Drops on the farm, in the hills, and in town stay put.

---

## Tools and the forge

Starting tools: 1 hoe, 1 watering can, 1 shovel, 1 axe. The honour store sells replacements (hoe 20G, watering can 25G, shovel 20G, axe 25G), always the basic tier, and plain wood at 25G each. A pickaxe is bought after the mine entrance is found, up to two on the farm.

Till needs the hoe in your hands or backpack. Water needs a watering can. Unearth needs the shovel. Chop needs the axe. Breaking rock needs the pickaxe. `wear <item>` moves a ring, boots, clothes, or tool from any backpack slot into its equip slot; `remove <item or slot>` puts it back, and is refused if the backpack is full. There is one ring slot, so a Promise Ring and a ring of self-reliance cannot be worn together.

Upgrade a hoe, watering can, axe, shovel, or pickaxe at the town forge (stand there, 5 energy, 8 ore of the next tier — one backpack stack). Each tool carries its own tier, so two hoes can be different tiers. You must carry the tool (hands or backpack), and the ore must be in your backpack: the forge never takes ore from the cabin chest (LUM-124, 2026-12-03). With more than one of the same tool, you use and forge the one in your hands, or else your best one in the backpack. The order is copper, then iron, then gold. Use cost becomes 8, then 6, then 4 (unearthing with a shovel: 4, 3, 2; a hills stump 16, 12, 8). Forge tiers do not add extra yield; pickaxe enchants do (see Runestones). Tools bought at the store start basic.

---

## The hills

Walk north from the cabin to a second 3×3: the hills. You arrive at the bottom-right hill (row 3, column 3). Walk south from that tile to come home.

Trees grow on their own: sapling (3 days) to young (4 days) to grown. They rest in winter: saplings, young trees and stumps put on no growth from the first winter dawn until spring, and a grown tree stays grown. `chop` a grown tree for 2-3 wood of its own kind: chestnut wood, oak wood or maple wood. A Yield enchant on the axe guarantees +1, so 3-4. The stump sits for 4 days; one in three stumps becomes a mushroom log, and the rest send up a new sapling. Unearth a stump (20 energy, shovel) for 1 wood of the stump's kind, leaving plain grass that will not resprout. A mushroom log gives no wood when unearthed.

**Kinds of wood.** Wood is chestnut wood, oak wood or maple wood, from the tree you chopped. Plain `wood` from older saves stays valid. Every plain-wood cost (the fireplace, the stove, building the chest) takes any wood, mixed freely: plain wood is used first, then chestnut, oak and maple. Each kind of wood has its own icon in both art styles. Floors need a specific kind (see Cabin floors); furniture that needs one comes later.

Every tree is a chestnut, an oak, or a maple. A chopped tree's stump keeps its kind, and a stump that resprouts grows a sapling of the same kind. Trees from before kinds existed were given one (a fixed mix per farm).

**Tree seeds.** The honour store sells tree seeds in spring, summer, and autumn (not winter):

| Seed | Price | Grows |
|---|---|---|
| Chestnut | 40G | chestnut tree |
| Acorn | 30G | oak |
| Maple seed | 35G | maple |

`plant <seed>` on an empty hills grass or hillside tile (no tree, stump, log, or forage; not the mine entrance) for 10 energy, in spring, summer, or autumn. It becomes a sapling and grows like any other tree. In the web UI, P plants in the hills the same way it plants on the farm: one tree seed in the backpack plants at once, and several cycle with P and confirm with Enter.

**Chestnuts.** On the first dawn of autumn, every grown chestnut tree drops one chestnut under it (once a year per tree). `forage` it (5 energy, foraging XP). The tree is drawn with a few tiny chestnuts at its base while the dropped nut is still there. A chestnut is the same item as the store's chestnut: roast it at the kitchen, or plant it for another tree. Oaks and maples drop nothing yet.

**Autumn sprouting.** Each autumn, one or two chestnut saplings sprout on their own on empty hills grass: one on the first day of autumn, and a second on a later autumn day (10% a day) if the hills have room. They never land on a tile with a tree, stump, log, or forage. A mushroom log that rots away still leaves plain grass.

Mushroom logs last one year (60 days). Every 3 days in season they may sprout oyster mushrooms. Oyster mushrooms (and wild autumn mushrooms) are not safe to eat raw; cook them into mushroom soup.

Wild plants can be foraged (5 energy) in season, 0 to 2 new plants a day, with at most 2 waiting on the hills at once:

| Season | Forage | Eat raw (fast + slow) | Notes |
|---|---|---|---|
| Spring | Wild onion | 3 fast + 3 slow | Also cooks into onion soup |
| Summer | Wild berry | 8 fast, crash 4 | Cooks into wild berry jam |
| Autumn | Wild mushroom | — | Cook into mushroom soup |
| Winter | — | — | No wild forage |

The stall buys foraged goods (LUM-123, 2026-12-03): wild onion 8G, wild berry 10G, wild mushroom 8G, oyster mushroom 6G. Prices are in `rules.json` (`hills.forage_sell_prices`). You can also cook them, or eat the ones that are safe raw.

**Spring wildflowers (LUM-116).** A prairie crocus may bloom in the hills in spring only, on empty grass or hillside, apart from the ordinary forage cap of 2. Each spring dawn there is a 35% chance of one more (at most 1 in the hills at once). `forage` picks it (5 energy). It is not food. The stall pays 15G, and it can be given to your partner (`give crocus 1 to <name>`), who smiles at it. Chance and cap: `rules.json` `hills.wildflowers`.

**Dandelions (LUM-116).** Dandelions replace the old farm weeds. They use the same growth and spawn rules (1–2 new plants a day on planted or tilled plots; a young plant left until the next dawn becomes weedy and slows the crop). They sit small in the tile corners, in two stages. `pluck` (key Q, 5 energy) clears the dandelion either way. Each dandelion on the plant has a 50% chance to be kept, because sometimes the root breaks off, and each one is rolled separately: a young plant gives 0 or 1 dandelion, and a fully grown one gives 0 to 2 (`weeds.pluck_keep_chance` in rules.json). The stall pays 1G, and they can be given as a gift. A dandelion can be eaten raw for +1 fast and +1 slow. Two dandelions make dandelion tea at the kitchen (see Kitchen window). They do not grow in the hills.

The boarded mine entrance is on the north-centre hill (row 1, column 2). Finding it lets the shop sell a pickaxe. `enter mine` with a pickaxe in the pack pries the boards.

---

## Fishing

The centre hills tile (row 2, column 2) is a pond. Older farms get it on load: a tree or mushroom log that stood there moves to the first empty hills tile (or replaces a plain stump, whose wood is left on the pond bank), and any forage there is left on the bank.

**Casting.** In the web, **F** casts (F is Fertilize on the farm and Fish at the pond; if you can't cast, it says why). Stand on the pond with a fishing rod in your hands or backpack and bait in your backpack, then `fish`. A cast always uses your leftmost bait and spends one of it, catch or not. The legal action names the bait, its energy, minutes, and the bite chance, for example `fish (worm, 10 energy, 20 min, about 50% bite)`; the web button reads `Fish with worm (...)`. Move a different bait left in the backpack to use it. `fish worm` is accepted only when worm is already the leftmost bait.

**Energy.** A cast costs 10 energy, 15 in a storm. The Magic Fishing Rod takes 3 off.

**Bites.** Base bite chance: clear 50%, cloudy 55%, rain 70%, storm 65%, snow 55%, aurora 60%. Dough bait is −10, a minnow +5. Each fishing level adds 2% (level 0 adds nothing), and the Magic Fishing Rod adds 15%, up to 95%.

**Which fish.** Common fish weigh 60, uncommon 25, rare 8. A fish's favourite weather multiplies it by 2.5. Storms and aurora nights triple the rare fish. Clear days favour commons (×1.5) and halve the rares. The Magic Fishing Rod makes uncommons ×1.5 and rares ×2.5.

**Bait.**
- Dough bait (honour store, 3G) only tempts common fish.
- Worms take most fish. `dig worms` on any farm plot with a shovel (10 energy, once per plot a day, crops are not harmed). The chance is 35% on clear days, 50% cloudy, and 80% in rain or storm. A find is 2 worms when it is wet, 1 otherwise. There are none in winter, when the ground is frozen.
- A minnow is both a catch and a bait. Pike and sturgeon take only a minnow.

**Overfishing.** Each catch of a species this week cuts its weight by 20%, down to 40%. Pressure resets each 7-day week and is shared by the farm.

**Winter.** The pond freezes, and you ice fish through a hole for a separate winter set.

| Season | Fish (rarity, bait, best weather, stall price) |
|---|---|
| Spring | minnow (common, dough or worm, cloudy, 4G; also summer), sunfish (common, dough or worm, clear, 12G), rainbow trout (uncommon, worm or minnow, rain, 30G), golden carp (rare, worm, storm, 90G) |
| Summer | minnow, bluegill (common, dough or worm, clear, 12G), catfish (uncommon, worm, rain, 32G), largemouth bass (uncommon, minnow or worm, cloudy, 35G), sturgeon (rare, minnow, storm, 100G) |
| Autumn | perch (common, dough or worm, cloudy, 14G), carp (common, dough or worm, rain, 15G), pike (uncommon, minnow, storm or cloudy, 40G), salmon (rare, worm or minnow, rain, 85G) |
| Winter (ice) | smelt (common, dough or worm, snow, 10G), burbot (uncommon, worm or minnow, snow, 34G), lake trout (uncommon, minnow or worm, clear, 38G), aurora char (rare, worm or minnow, aurora, 120G) |

**Selling and cooking.** Fish sell at the stall for the prices above. At the kitchen any fish of a tier becomes that tier's sashimi (no stove needed), grilled fish, or chowder with a potato and milk (see Cooking and the fish tiers). Raw fish cannot be eaten.

**The Magic Fishing Rod** is earned, not bought. Enchant the rod at the Creation Table on an aurora night (`enchant rod magic`). It needs fishing level 7, 10 runestones, and 100 energy. It is shown as Magic Fishing Rod.

**The fish book.** `fishbook` (or `fish book`, also `python3 cli.py fishbook`) lists every species. A caught fish has a page with its season, favourite weather, baits, price, who caught it first and when, the weathers it has been caught in, and how many were caught this week. Uncaught fish show only their rarity and season. On the web the fish book is a **Fish book** tab inside the Journal (button Journal, key J), next to the season tabs, instead of a sidebar panel. The book is shared by the farm.

Not built yet: crafted bait from garden scraps, and the worm bin (a cellar upgrade).

---

## The mine

The mine is a 3×3 on each floor, floors 1 to 25. Floors re-roll each season. The ladder down is hidden under a plain stone on ordinary floors, or standing open on a safe floor. Breaking the hidden stone uncovers the way down.

Every fifth floor (5, 10, 15, 20, 25) is safe: no rocks, no slimes, and a lantern. `rest` at the lantern once a day, on that floor, to recover 25 energy (not above your usual 100 cap).

Ordinary-floor rocks, out of 100 (the rest is plain stone; runestone is taken from that remainder):

| Floors | Copper | Iron | Gold | Runestone |
|---|---|---|---|---|
| 1–4 | 40 | 0 | 0 | 3 |
| 6–9 | 50 | 15 | 0 | 6 |
| 11–14 | 20 | 45 | 5 | 9 |
| 16–19 | 10 | 35 | 25 | 12 |
| 21–24 | 0 | 20 | 45 | 16 |

**Mine elevator.** The centre tile of floor 1 and of every fifth floor (5, 10, 15, 20, 25) belongs to the elevator: no rock, hidden-ladder stone, ladder, lantern or shaft up is ever put there, and the guaranteed runestone floor (6 to 9) is unaffected. Floor 1 always has the elevator car. Floors 5, 10, 15 and 20 have an elevator stop (rails around a shaft going down) and floor 25 a final platform (rails, solid boards, no shaft); each starts broken. Standing on it, `repair elevator` costs 5 wood from the backpack and 10 energy (`mine.elevator.repair`, `action_energy.repair_elevator`). Once a stop is repaired, `elevator <floor>` (or `ride elevator <floor>`) on the floor 1 car rides to the centre of that stop for 5 energy (`action_energy.ride_elevator`), and `elevator 1` from a repaired stop rides back up to floor 1; stops do not ride to each other. Repairs are save-level (`mine_elevator.repaired`), shared by both players, and persist through season resets while the rest of the mine re-rolls; older saves default to none repaired, and a centre tile already holding a rock, shaft, ladder or lantern is cleared and the feature moved to another tile.

**Runestone floor.** Each season one ordinary floor from 6 to 9 is a full runestone floor: every rock on it is runestone ore (except the plain stone over the hidden ladder), and exactly one of those rocks is a Pure Runestone Ore, the rest drop ordinary ore. The floor and the pure rock are picked from the farm's weather seed, the season and the year, so they are stable across reloads and re-roll with the season. Other floors keep the odds above. The range is `mine.runestone_floor` in `rules.json`. A floor already generated before this change keeps its old layout for that season.

Plain stone on floors 1–4 can drop quartz (15% chance, plus any gem bonus from a pickaxe enchant). Improved Yield adds +5 to that chance; Superior Yield adds +10. Those enchants also have a 25% or 50% chance to yield one extra ore when you break a rock.

Grey slimes appear from floor 6 on, never on safe floors. A slime has 20 HP and deals 8 damage. `strike` (5 energy) when you stand on the same tile; a strike deals 10 damage. The slime hits back unless that blow defeats it. Walking off the tile, or breaking a rock on it, gives the slime a free hit (its usual 8 damage). There is no separate flee action. A defeated slime drops goo (the stall pays 8G). Counts per floor: 0–1 on floors 6–9, 0–2 on 11–14, 1–2 on 16–19, and 1–3 on 21–24.

---

## Runestones and enchanting

A Crafting Table can be built in the middle of the cabin (row 2, column 2) by standing on that tile and using `build table` (8 wood, 25 energy). Upgrade it with `upgrade table` (2 runestone ore, 5 energy) to make the Creation Table. The tile description and table window follow those stages: before anything is built they explain the 5-wood build; after the Crafting Table is built they mention only the 2-runestone-ore upgrade; once it is the Creation Table, build and upgrade text is omitted. Until it is upgraded, the table has no runestone, enchant or ring-carving work. Craft runestones at the Creation Table any day: 1 runestone ore becomes 1 runestone, for 5 energy. Farms that already have the Creation Table keep it.

Enchanting happens only on an aurora night, at the table:

| Enchant | On | Need | Cost | Effect |
|---|---|---|---|---|
| Improved Yield | Pickaxe | Mining level 5 | 5 runestones, 50 energy | 25% chance of +1 ore; +5 quartz chance |
| Superior Yield | Pickaxe | Mining level 10 | 10 runestones, 100 energy | 50% chance of +1 ore; +10 quartz chance. Replaces Improved Yield. |
| Nimble | Boots you are wearing | Overall level 10 (out of 70) | 10 runestones, 100 energy | Paid steps cost 1 less. Cabin walking stays free. |
| Travel | Boots you are wearing | Overall level 20 (out of 70) | 15 runestones, 100 energy | Keeps Nimble's energy discount; walking takes 0 minutes (energy is still spent). Replaces Nimble. Shown as Travel Boots. |
| Yield | Axe (hands or backpack) | Woodcutting level 5 | 5 runestones, 50 energy | Guaranteed +1 wood per chop (3-4 total). |

Carving rings (also at the table, see Rings and the moon below) needs Pure Runestone Ore.

---

## Rings and the moon

**The moon.** Every day has a moon phase, five days to a cycle: new moon, waxing moon, full moon, waning moon, dark crescent. Day 1 is a new moon, so a 15-day season holds three cycles. It is worked out from the day number, so it needs no saving. `look` shows it ("Moon: full moon (night 3 of 5)."), and so do the forecast and the web status bar. The dark crescent is lit on the left on odd cycles and on the right on even cycles; the name stays "dark crescent".

**Pure Runestone Ore.** A runestone rock gives 1 to 3 runestone ore. On a 1 in 10 roll it gives 1 Pure Runestone Ore instead (a perfectly smooth stone with no markings; the stall pays 150G, but rings are what it is for). The pickaxe yield enchant adds to ordinary ore only. The rates are in `rules.json` under `mine.runestone_drop`. The season's runestone floor (floors 6 to 9) always holds exactly one.

**Promise Ring pair.** `carve promise ring` at the Creation Table, on an aurora night, with both players standing on the table tile. It costs 1 Pure Runestone Ore and 40 energy (the carver pays). Each player gets one Promise Ring in their backpack and wears it in the ring slot. The rings remember the day they were forged, shown when you hover over them. They give no stat bonus. Neither player may already own a Promise Ring, and neither may be wearing the ring of self-reliance. There are no vows in the game; those stay between you.

- Sleeping close: the +10 comfort bonus only applies when both players wear Promise Rings from the same forging, and both sleep in the double bed.
- Ringbearer's Call: `call ringbearer` is free and takes you to the other ringbearer, wherever they are (the mine and hills too). Both of you must be wearing your rings. The first charge is ready the day the pair is forged, and each anniversary of that day (every 60 game days) gives each of you a fresh charge. Unused charges do not stack. In the week before the anniversary, `look` mentions it and the forecast marks the day.

**Ring of self-reliance.** `carve ring of self-reliance`, alone at the Creation Table on a new moon night, for 1 Pure Runestone Ore and 40 energy. Wearing it adds a flat 20 to your energy cap (you wake with up to 120, and food and lantern rest fill to 120). It cannot be worn together with a Promise Ring: both rings use the single ring slot, you cannot carve it while wearing a Promise Ring, and a pair cannot be carved while either player wears it. Take it off whenever you like.

---

## Cooking

Cook at the kitchen (cabin row 3, column 2). First load the stove: stand there, with 1 wood in the backpack, for 5 energy. The stove stays lit for the rest of that day and goes out at dawn. Ingredients must be in the backpack, not the chest. Cold dishes (garden salad, strawberry milk, bread and butter, and the sashimi) are still made at the kitchen, but need no lit stove and no wood.

Jam and kabocha soup start in the recipe book. Other recipes are learned when your cooking level reaches the recipe's level (see Kitchen window), when you have all the ingredients at the cabin, or when you cook them. `recipes` lists the book. Only jams are sellable (strawberry, wild berry, rhubarb and rhubarb strawberry); other meals are for eating.

Strawberry jam can be made with June-bearing strawberries or everbearing strawberries (3 berries and 1 sugar). Wild berries have their own jam; they do not count as strawberries. Mushroom soup can use a wild mushroom or an oyster mushroom, plus milk.

**Pools.** A recipe can name a group instead of one item, and any member of the group goes in; the cheapest member is used first, so the better one is kept. The groups are: *a berry* (strawberry or everbearing strawberry: strawberry milk and rhubarb strawberry jam), *an onion* (grown onion or wild onion: onion soup), *a garden vegetable* (any crop vegetable, or a wild onion: garden soup), *a squash* (pumpkin or kabocha: three sisters) and *a jar of jam* (any jam: jam toast), plus the fish tiers below. Garden soup takes radish, lettuce, spinach, pea, beet, potato, bush bean, cucumber, zucchini, tomato, corn, onion, asparagus, carrot, turnip and wild onion (pumpkin, kabocha and rhubarb have their own dishes, so they are not in the pool); it is the safety net that keeps every vegetable useful. Onion soup was called wild onion soup; saves are migrated (see below).

| Recipe | Ingredients | Eat (fast + slow) | Sell? |
|---|---|---|---|
| Strawberry jam | 3 strawberries, 1 sugar | 32 fast, crash 12 | 90G |
| Wild berry jam | 3 wild berries, 1 sugar | 26 fast, crash 10 | 55G |
| Rhubarb strawberry jam | 2 rhubarb, 1 berry (strawberry or everbearing), 1 sugar | 34 fast + 4 slow, crash 10 | 95G |
| Kabocha soup | 1 kabocha | 10 fast + 45 slow | no |
| Pumpkin soup | 1 pumpkin | 10 fast + 42 slow | no |
| Garden soup | 3 garden vegetables, 1 milk | 16 fast + 38 slow | no |
| Rhubarb jam | 2 rhubarb, 1 sugar | 26 fast + 2 slow, crash 8 | 70G |
| Asparagus and peas | 1 asparagus, 1 pea, 1 butter | 14 fast + 30 slow | no |
| Succotash | 1 corn, 1 bush bean, 1 onion | 16 fast + 36 slow | no |
| Creamed spinach | 1 spinach, 1 milk, 1 butter | 10 fast + 28 slow | no |
| Three sisters | 1 corn, 1 bush bean, 1 squash (pumpkin or kabocha) | 14 fast + 44 slow | no |
| Root stew | 1 carrot, 1 turnip | 8 fast + 42 slow | no |
| Bread and butter | 1 bread, 1 butter | 12 fast + 10 slow | no |
| Jam toast | 1 bread, 1 jam (any kind) | 50 fast, crash 15 | no |
| Strawberry milk | 1 milk, 1 berry (strawberry or everbearing) | 32 fast + 13 slow, crash 10 | no |
| Buttered kabocha | 1 kabocha, 1 butter | 22 fast + 34 slow | no |
| Kabocha cream soup | 1 kabocha, 1 milk, 1 butter | 20 fast + 50 slow | no |
| Onion soup | 1 onion (grown or wild), 1 milk | 8 fast + 20 slow | no |
| Mushroom soup | 1 mushroom, 1 milk | 8 fast + 24 slow | no |
| Roasted chestnuts | 1 chestnut | 8 fast + 27 slow | no |
| Garden salad | 1 lettuce, 1 tomato, 1 cucumber | 22 fast + 14 slow | no |
| Roasted potatoes | 2 potatoes, 1 butter | 6 fast + 36 slow | no |
| Small fish sashimi | 1 small fish | 4 fast + 10 slow | no |
| Protein fish sashimi | 1 protein fish | 4 fast + 19 slow | no |
| Fatty fish sashimi | 1 fatty fish | 4 fast + 34 slow | no |
| Grilled small fish | 1 small fish | 8 fast + 19 slow | no |
| Grilled protein fish | 1 protein fish | 7 fast + 29 slow | no |
| Grilled fatty fish | 1 fatty fish | 7 fast + 44 slow | no |
| Small fish chowder | 1 small fish, 1 potato, 1 milk | 22 fast + 34 slow | no |
| Protein fish chowder | 1 protein fish, 1 potato, 1 milk | 21 fast + 44 slow | no |
| Fatty fish chowder | 1 fatty fish, 1 potato, 1 milk | 30 fast + 50 slow | no |

**Fish tiers.** Dishes are made per tier, not per fish, so there are nine fish dishes instead of forty-eight. Any fish of the tier goes in, and the cheapest one is used first (a rare catch is kept). Every fish has one tier, set in `fishing.py` (`FISH_TIER_OF`) and shown in the fish book as "cooks as ...":

| Tier | Fish | Why |
|---|---|---|
| Small fish | minnow, smelt, sunfish, bluegill, perch | Lean, few-bite fish. A light meal, with more of it as fast energy. |
| Protein fish | rainbow trout, largemouth bass, pike, catfish, burbot, lake trout, carp | Firm, white-fleshed meat fish. A balanced mid-sized meal. |
| Fatty fish | salmon, golden carp, sturgeon, aurora char | Oily, rich fish. Big meals that are mostly slow energy. |

Each dish's numbers are roughly the average of the old per-fish dishes in its tier, nudged for flavour (small a little faster, fatty a little slower). **Sashimi** is sliced raw at the kitchen and needs no fuelled stove (no wood); grilled fish and chowder still need the stove. Each costs 5 energy to craft. Each tier has its own picture for each dish (nine pictures, in both art styles). Typing an old name (`craft grilled fish`, `craft sunfish sashimi`) is refused with a hint naming the tier dish.

Chowder is the grilled numbers plus 6 fast and 15 slow, then +8 fast on every chowder (slow stops at 50, and any overflow goes to fast; fatty chowder is 21 + 59 before the cap, so 30 + 50).

Saves from before the tiers are migrated by `migrate_state`: old per-fish dishes and the older generic grilled fish, fish chowder and sashimi in a backpack, the chest, the ground, the stall or the recipe book become the matching tier dish (the generic ones become the protein tier). Nothing is edited by hand.

**Recipe gaps (2026-12-03).** Six dishes were added so no crop is left without a use. Garden soup is the pooled safety net (any 3 garden vegetables plus milk). Rhubarb jam is the plain jar (2 rhubarb and sugar, sells 70, less than the strawberry mix). Asparagus and peas, creamed spinach and succotash cover the spring crops and winter spinach. Three sisters is corn, bush bean and a squash. It takes pumpkin or kabocha, not zucchini: the old garden trio is a *winter* squash (it keeps, it is starchy and fills you up), which is why the dish is slow-leaning, while zucchini is a summer squash and is already a garden soup vegetable. Pumpkin is used first (it is the cheaper squash), so the kabocha is kept for kabocha dishes. Its 14 fast + 44 slow (58 total) sits above succotash (52) and below kabocha cream soup (70), so it never beats the best soup. Succotash stays corn, bean and onion, so the two are different dishes.

**Migration.** Wild onion soup was renamed onion soup (same numbers, same art). `migrate_state` calls `migrate_renamed_items` first, which renames `wild_onion_soup` to `onion_soup` in backpacks, the chest, the ground, the stall, old count maps and each player's recipe book (without doubling an entry). The old name still works when typed (`craft wild onion soup`). The fish-tier migration (above) uses the same function; it was called `migrate_fish_dishes`.

Crafting a meal costs 5 energy.

---

## The cabin

The cabin is its own 3×3 room. Enter from the farm cabin tile; you arrive at the door. Leave through the door, or walk to it (free) and step out onto the farm doorstep. Being anywhere inside (or on the farm cabin tile) counts as "in the cabin" for sleep. Sleeping close also needs the double bed, with both of you on that tile.

```
      col 1          col 2              col 3
row 1 single beds / double bed     chest              stairs (or floor until the cellar is built)
row 2 floor          Crafting Table / Creation Table     fireplace
row 3 door           kitchen            Kotatsu / kotatsu table
```

**Beds.** A new farm starts with two single beds side by side on the bed tile (row 1 col 1). Stand there and `build double bed` or `upgrade bed` (8 wood from the backpack, 25 energy) to replace them with a double bed. There is no ring gate on the upgrade. One stack of 8 wood is the standard build price (Rick, 2026-12-03): the chest, the Crafting Table, the double bed upgrade and the cellar (plus 16 stone) each use 8 wood. Existing farms that already had the original double bed keep it (`bed_kind` is filled in as `double` on load). If the cabin somehow has no bed, `build bed` (5 wood, 25 energy) places the singles. Generic wood costs — beds, the chest, the Crafting Table, and fireplace or stove fuel — accept any mix of plain, oak, chestnut, or maple wood. Floors still need a matching kind.

**Cabin floors.** The room starts with the original honey-coloured planks. Inside the cabin, `lay chestnut floor`, `lay oak floor` or `lay maple floor` (also `lay floor oak`) costs 1 piece of that wood from your backpack (the plain `wood` and the other kinds do not count) and 10 energy (`action_energy.lay_floor`). The floor is a cabin setting (`cabin_floor` in the save: chestnut, oak or maple; absent means the original), the same for both players, and only changes the look. You cannot lay the floor you already have; laying a different one replaces it, and the wood is not refunded. The action appears in Legal Actions anywhere in the cabin, only for woods you carry.

**Cellar.** Stand on the north-east cabin floor (row 1 col 3) and `build cellar` (8 wood and 16 stone from the backpack, 25 energy) to open stairs down to a 3×3 room under the cabin. The floor is cobblestone. The room starts bare: no casks, drying racks, worm bin, root bins or other furniture yet (those come in a later pass). `enter cellar` from the stairs goes down (free); `leave cellar` climbs back up (free), walking to the stairs first if you are on another cellar tile. In the web view, E on the cabin stairs goes down, and E on the cellar stairs goes back up. Walking in the cellar is free, like the cabin. Being in the cellar counts as being in the cabin for sleep: ending a turn there is a cabin night, and you wake at the bed. You cannot go to town or the hills from the cellar — climb the stairs first. Existing farms start with the cellar unbuilt (`cellar_built` is filled in as `false` on load).

The farm around it:

```
      col 1      col 2      col 3
row 1 farmland   farmland   CABIN  ← north to the hills, east to town
row 2 farmland   farmland   farmland
row 3 farmland   farmland   farmland
```

Rows and columns are 1-indexed. Row 1 is the top, column 1 is the left.

---

**Kitchen window (LUM-119, 2026-12-04).** Using the kitchen (E, or the Kitchen button that appears there) opens a cooking popup like the crafting table's. The sidebar recipe book is gone.

- **Recipes you can make right now.** The popup lists only recipes you know and have the backpack ingredients for (and that the stove allows). The search box filters that list; it does not reveal recipes you haven't learned.
- **Tossing.** Click backpack ingredients to toss them into the pot, or type `cook <ingredients>` (for example `cook 2 dandelion`, `cook 1 potato and 1 onion`). An exact match of a recipe's ingredients makes that dish. Anything else makes **ingredient soup**: 2 fast, 4 slow, not sellable. Ingredient soup is cooked, so it needs the stove lit; if the stove is out, the toss is refused and nothing is used.
- **Choosing.** Some tossed sets fit two dishes (one fish makes sashimi or grilled fish). The popup offers both; in chat, put the choice first: `cook sashimi 1 minnow` or `cook grilled 1 minnow`. If the stove is out, only sashimi is possible.
- **Early discovery.** Tossing an exact recipe you haven't learned yet cooks it and discovers it.
- **Cooking skill.** Cooking is the eighth skill (same XP curve, level cap 10; overall cap is now 80). XP: a dish 5, ingredient soup 2, plus 5 the first time cooking discovers a recipe (`xp.cooking` in rules.json).
- **Learning by level.** Each recipe has a cooking level (`cooking.recipe_levels` in rules.json): 0 strawberry jam, kabocha soup; 1 roasted chestnuts, pumpkin soup, bread and butter, root stew; 2 onion soup, mushroom soup, strawberry milk, dandelion tea; 3 jam toast, buttered kabocha, roasted potatoes, garden salad; 4 garden soup, rhubarb jam; 5 asparagus and peas, succotash, creamed spinach; 6 three sisters, kabocha cream soup, rhubarb strawberry jam; 7 small fish sashimi and grilled small fish; 8 protein fish sashimi, grilled protein fish, small fish chowder; 9 fatty fish sashimi, grilled fatty fish, protein fish chowder; 10 fatty fish chowder. The older rule still works: holding all of a recipe's ingredients at the cabin discovers it.
- **Cooked food bonus.** Eating a cooked dish gives +1 slow energy per 2 cooking levels of the eater, up to +5 (level 10). Raw foods, including a raw dandelion, get no bonus.
- **Dandelion tea.** 2 dandelions, cooked on the stove, +1 fast and +5 slow (plus the cooking bonus). There is no water ingredient in the game, so it takes only the dandelions. Cooking level 2.
- Saves get a cooking XP entry of 0 and a pluck roll counter through `migrate_state`.

## Skills

There are eight skills, each capped at level 10. Overall level is the sum of the eight (it starts at 0 and caps at 80). Skills start at level 0 (0 XP); the XP curve is the same list as before, offset by one, with a last 500 XP step so level 10 is 2500. Thresholds for levels 0–10 are 0, 40, 100, 200, 350, 550, 800, 1100, 1500, 2000, and 2500 XP. Nimble (overall 10) and Travel (overall 20) stay as they are.

| Skill | XP |
|---|---|
| Mining | Stone 2, copper ore 5, iron ore 8, gold ore 12, runestone ore 15, plus 5 if the rock dropped quartz |
| Woodcutting | 5 per grown tree chopped |
| Farming | 1 to plant, 4 to harvest a one-and-done crop (watering grants none; perennial, regrowing, and frost-bitten harvests grant no farming XP today) |
| Foraging | 3 per pick |
| Combat | 10 per slime |
| Fishing | Common fish 5, uncommon 10, rare 20; a cast with no catch 1 |
| Magic | 50 the first time each player puts on each Promise Ring (a ring is one forging, `forged_<day>`; wearing it again earns nothing; a ring of a later forging earns again). An enchant earns 1 per 2 energy spent: Magic Rod 50 (100 energy), Superior Yield and Nimble and Travel 50, Improved Yield and the axe Yield 25 (50 energy). Each runestone crafted at the Creation Table earns 5 (LUM-127, 2026-12-03). Ring carving earns none. Magic unlocks nothing yet. |
| Cooking | A dish cooked at the kitchen 5, ingredient soup 2, and 5 more the first time a recipe is discovered by cooking it (LUM-119) |

Saves from before Magic existed were caught up once on load: a Promise Ring already being worn paid its 50, and enchants already in the event log paid 1 XP per 2 energy they cost. A ring still in a backpack pays when it is first worn.

---

## Planned changes

These are not in the game yet. Details live in [ROADMAP.md](ROADMAP.md).

- Tool upgrades cost 8 ore per tier (one backpack stack; Rick, 2026-12-03). Chest upgrades also cost 8 copper, 8 iron and 8 gold, flat, because chests are quality of life (Rick, 2026-12-03).
- Picking items up off the ground costs 1 energy and 1 minute (Rick, 2026-12-03). Taking from the chest or stall stays free.
- More cabin flooring (tile, stone, bought from rotating honour-store stock) is planned as part of decorating the cabin. Chestnut, oak and maple floors are already in.
- See the Bugs section of [ROADMAP.md](ROADMAP.md#bugs) for open bugs that change how a rule feels, including carry blocked by a sleeping bag.


## Kotatsu the cat and mice

- **Mice.** Each dawn, if the chest holds 8 or more food items, there is a 1 in 5 chance that mice eat 1 stored food item (the cheapest one). Below 8 stored food, no mice come. Pantry food never counts toward the 8 and is never eaten.
- **Arrival.** Kotatsu moves in after a player first fishes, or the first time mice eat stored food. She curls up at row 3 col 3 in the cabin (the south-east floor).
- **Hunting.** While Kotatsu is here, mice visits are stopped and each one counts as a hunt.
- **Leaving.** After 3 hunts, at the end of the season she wanders off unless she got a treat during that season. A treat is a cat treat from the honour store (10G) or any fish. Stand at row 3 col 3 and use `treat kotatsu` or `give Kotatsu <cat treat or fish>`.
- **Coming back.** If she has left and mice strike again, she comes back.
- **Kotatsu table.** Stand at row 3 col 3 and use `build kotatsu` (4 wood and 4 stone from your backpack). Eating while standing at the built kotatsu gives +5 comfort toward the next morning's energy.

## Kitchen pantry

- **Build.** Stand at the kitchen (row 3 col 2) and use `build pantry` (4 wood from your backpack). The Pantry button in the kitchen window also offers the build.
- **Storage.** 12 slots, food only, stacks of up to 8. Open it with the Pantry button in the kitchen window. Drag stacks between the backpack and the pantry, like the chest (`transfer pack <n> pantry <n>`). You must stand at the kitchen.
- **Mice.** Pantry food never counts toward the 8 stored food that attracts mice, and mice never eat it.
