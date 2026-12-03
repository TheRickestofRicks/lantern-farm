#!/usr/bin/env python3
"""Lantern Farm command line.

Default player and names come from config.local.json (see config.example.json).
"""

from __future__ import annotations

import sys

from describe import describe_state, format_season_journal, look
from engine import do_action, normalize_season, parse_player, session
from hey_notify import maybe_notify_after_end_turn


def usage() -> str:
    from config import default_cli_player, default_web_player, display_name, player_ids, starting_player, title
    ids = player_ids()
    cli_p = default_cli_player()
    web_p = default_web_player()
    start = starting_player()
    id_list = " or ".join(ids)
    examples = "\n".join(f'  python3 cli.py --player {i} do "<action>"' for i in ids)
    return f"""{title()}

  python3 cli.py look
  python3 cli.py recipes
  python3 cli.py fishbook
  python3 cli.py journal
  python3 cli.py journal summer
  python3 cli.py log export [--strip-notes] [--days 5-10] [--streamer] [--messages]
  python3 cli.py do "<action>"
{examples}
  python3 cli.py saves
  python3 cli.py new "Farm name"
  python3 cli.py load <slot>
  python3 cli.py rename <slot> "New name"

The CLI plays as {display_name(cli_p)} ({cli_p}) by default. The web page plays as {display_name(web_p)} ({web_p}).
Use --player {id_list} to override (before or after the subcommand).

Game log: every move, action, item gained or lost, sleep, dawn and collapse is
recorded in the save. `log export` prints it as plain text to copy. --strip-notes
removes end-turn notes and any other text players wrote. --days takes 5, 5-10,
5- or -10. --streamer applies the same redaction as the web page's streamer
mode (names become Player 1 and Player 2, or --nick1 and --nick2) and strips
notes unless you add --keep-notes. --messages adds the game's own message for
each action. No tokens, config values or file paths are ever included.

Actions:
  move up|down|left|right
  move to <row> <col>
  go cabin
  till                    (or till <row> <col> — you must be on that tile)
  plant <kind>            (or plant <row> <col> <kind>)
  water                   (or water <row> <col>)
  harvest                 (or harvest <row> <col>)
  pluck                   (or pluck <row> <col>)
  unearth                 (or unearth <row> <col> — shovel in the backpack; removes the plant and untills)
  chop                    (on a grown tree in the hills; axe in the backpack)
  forage                  (on a forage tile in the hills)
  eat <crop>
  pass turn               (hand the turn over; your day is not over)
  buy <kind> <count>      (at the cabin)
  sell <kind> <count>     (at the cabin, from backpack or chest)
  take <item> [count]     (chest to backpack, at the cabin; count or all)
  drop <item> [count]     (backpack to chest, at the cabin; count or all)
  craft <recipe>          (at the cabin; only recipes you can cook are listed)
  recipes                 (the recipe book of discovered recipes)
  fish                    (at the hills pond, with a rod; uses your leftmost bait)
  dig worms               (on a farm plot, with a shovel; not in winter)
  fishbook                (the farm's fish book; also `fish book`)
  end turn
  end turn <note>
  end turn: <note>

You can only till, plant, water, harvest, pluck, or unearth the tile you are standing on.
Till needs a hoe in your backpack; unearth needs a shovel; water needs a watering can. There is one hoe, one shovel, and two cans in the world; they start in the cabin chest. Each player has a
4-slot backpack (tools take a slot each). Harvest goes into the backpack — if it is
full, walk home and drop something first. Buy, sell, take, drop, and craft
are done at the cabin. The shop also sells bread (8G), butter (10G), and milk
(8G) year-round. Open the recipe book with `recipes`; jam and kabocha soup
start discovered, and a recipe is learned when you first have all its
ingredients at the cabin (or cook it). Only cookable discovered recipes appear
as craft actions. Kitchen recipes include bread and butter, jam toast,
strawberry milk, buttered kabocha, kabocha cream soup, garden soup (any three
garden vegetables and milk), rhubarb jam, asparagus and peas, succotash,
creamed spinach and the three sisters. Cold dishes (salad, strawberry milk,
bread and butter, sashimi) need no stove wood.

Each step costs 5 energy, including diagonals. Harvest, buy, sell, eat,
take and drop are free; crafting costs 5 energy. Eat from the backpack (up to 3 meals a day).
Food gives fast energy now, slow energy as you work, or both; sugary food (strawberries, jams,
jam toast, strawberry milk) brings a sugar crash and can't be eaten at full energy. Raw fish is
prepared by tier at the kitchen first (small, protein or fatty fish sashimi needs no fire). Examples (fast / slow / crash):
strawberry 22/0/8, potato 2/10/0, kabocha soup 10/45/0, root stew 8/42/0, jam toast 50/0/15.
`recipes` and each eat button show every split.

Ending your turn in the cabin is sleep — next day you wake there with 100
energy. Ending it anywhere else is passing out — you wake where you fell
with 50 energy. When both have ended their turn, the day advances and it
becomes {display_name(start)}'s turn.
You can leave a short note:  python3 cli.py do "end turn water the kabocha"
or  python3 cli.py do "end turn: water the kabocha"

End-turn notes are kept in a journal for the current year, one page per
season (spring, summer, autumn, winter). `look` shows the last 15 notes.
`python3 cli.py journal` prints this year's journal; add a season (fall
means autumn) to read just that page. Older years are archived and not shown.

Rows and columns are 1-indexed. Row 1 is the top, col 1 is the left.
The cabin is top-right (row 1 col 3) and cannot be farmed.

Crops: the shop sells a seed when the days left in this season plus the following consecutive growing seasons are enough for it to finish (planting today still gets tonight's growth). June-bearing strawberry seeds (15G) and everbearing strawberry starters (40G) follow that window; everbearing also uses a spring-and-summer shop list. June-bearing plants establish the first year and fruit every 7 days through spring into early summer after their first winter, then rest through autumn and winter. Everbearing starters settle in 4 days and fruit every 7 days from spring through summer into early autumn, resting only in winter. Both live two years and may send runners. Staples stay in the shop year-round: bread, butter, milk, sugar, and herbal tea (15G; drink one a day for +10 energy tomorrow if you sleep in the cabin).
"""






def _new_farm_line() -> str:
    from config import display_name, flavor, starting_player
    text = flavor("new_farm", starter=display_name(starting_player()))
    if not text:
        text = f"A new farm is ready — day 1, spring, {display_name(starting_player())}'s turn."
    if not text.endswith("\n"):
        text = text + "\n"
    return text + "\n"

def parse_argv(argv: list[str]) -> tuple[str, list[str], str | None]:
    """Return (player, remaining args, error). CLI default comes from config."""
    from config import default_cli_player, player_ids
    player = default_cli_player()
    out: list[str] = []
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in {"--player", "-p"}:
            if i + 1 >= len(argv):
                return player, out, "Usage: --player " + "  or  --player ".join(player_ids())
            player = argv[i + 1]
            i += 2
            continue
        if arg.startswith("--player="):
            player = arg.split("=", 1)[1]
            i += 1
            continue
        out.append(arg)
        i += 1
    key, err = parse_player(player)
    if err or not key:
        return player, out, err or ("Players are " + " and ".join(player_ids()) + ".")
    return key, out, None


def _run_do(player: str, action: str) -> int:
    """Apply one farm action and print its message to stdout. Never silent."""
    if action.lower() == "look":
        sys.stdout.write(look(viewer=player))
        return 0
    if action.lower() in {"new", "reset"}:
        sys.stderr.write('To start a new farm, run: python3 cli.py new "Farm name"\n')
        return 2
    with session(write=True) as (state, crops):
        ok, message = do_action(state, crops, action, player=player)
        text = (message or "").strip() or ("Couldn't do that." if not ok else "Done.")
        sys.stdout.write(text + "\n")
        if ok:
            maybe_notify_after_end_turn(player, state, ok)
            sys.stdout.write("\n")
            sys.stdout.write(describe_state(state, crops, viewer=player))
        return 0 if ok else 1


def _run_log(args: list[str]) -> int:
    """python3 cli.py log export [--strip-notes] [--days A-B] [--streamer] ..."""
    import eventlog

    usage_text = (
        "Usage: python3 cli.py log export [--strip-notes] [--keep-notes] [--days 5-10]\n"
        "                                 [--streamer] [--nick1 NAME] [--nick2 NAME] [--messages]\n"
    )
    if not args or args[0].lower() not in {"export", "show", "copy"}:
        sys.stderr.write(usage_text)
        return 2
    strip = keep = streamer = verbose = False
    days = None
    nicks = ["", ""]
    rest = list(args[1:])
    i = 0
    while i < len(rest):
        arg = rest[i]
        key, eq, value = arg.partition("=")
        if key == "--strip-notes":
            strip = True
        elif key == "--keep-notes":
            keep = True
        elif key == "--streamer":
            streamer = True
        elif key == "--messages":
            verbose = True
        elif key in {"--days", "--nick1", "--nick2"}:
            if not eq:
                i += 1
                if i >= len(rest):
                    sys.stderr.write(usage_text)
                    return 2
                value = rest[i]
            if key == "--days":
                days = value
            else:
                nicks[0 if key == "--nick1" else 1] = value
        else:
            sys.stderr.write(usage_text)
            return 2
        i += 1
    try:
        eventlog.parse_day_range(days)
    except ValueError as exc:
        sys.stderr.write(str(exc) + "\n")
        return 2
    # Streamer mode strips notes by default; --keep-notes opts back in.
    strip = strip or (streamer and not keep)
    with session(write=False) as (state, _crops):
        sys.stdout.write(
            eventlog.format_export(
                state, strip_notes=strip, days=days, streamer=streamer,
                nicknames=nicks, verbose=verbose,
            )
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    player, args, err = parse_argv(raw)
    if err and (not args or args[0] in {"-h", "--help", "help"}):
        # Allow --help even if --player was malformed; otherwise report the flag error.
        if not args or args[0] in {"-h", "--help", "help"}:
            sys.stdout.write(usage())
            return 0
    if not args or args[0] in {"-h", "--help", "help"}:
        sys.stdout.write(usage())
        return 0
    if err:
        sys.stderr.write(err + "\n")
        return 2
    cmd = args[0].lower()
    import saves
    # Live farm only: copy state.json into the permanent First Farm slot once.
    if cmd in {"look", "do", "journal", "log", "recipes", "recipe", "fishbook", "saves", "new", "reset", "load", "rename"}:
        saves.maybe_migrate_live()
    if cmd in {"saves", "save", "slots"}:
        sys.stdout.write(saves.format_slot_list())
        return 0
    if cmd == "load":
        token = " ".join(args[1:]).strip()
        if not token:
            sys.stderr.write("Usage: python3 cli.py load <slot>\n")
            return 2
        ok, message, _slot = saves.load_slot(token)
        sys.stdout.write(message + "\n")
        if ok:
            sys.stdout.write(look(viewer=player))
        return 0 if ok else 1
    if cmd == "rename":
        if len(args) < 3:
            sys.stderr.write("Usage: python3 cli.py rename <slot> \"New name\"\n")
            return 2
        ok, message, _slot = saves.rename_slot(args[1], " ".join(args[2:]))
        sys.stdout.write(message + "\n")
        return 0 if ok else 1
    if cmd == "look":
        sys.stdout.write(look(viewer=player))
        return 0
    if cmd in {"recipes", "recipe"}:
        from engine import format_recipe_book, load_rules
        with session(write=True) as (state, crops):
            sys.stdout.write(format_recipe_book(state, crops, load_rules(), player=player))
        return 0
    if cmd == "fishbook" or (cmd == "fish" and [a.lower() for a in args[1:2]] == ["book"]):
        from fishing import format_fish_book
        from engine import load_rules
        with session(write=False) as (state, _crops):
            sys.stdout.write(format_fish_book(state, load_rules()))
        return 0
    if cmd == "journal":
        season = " ".join(args[1:]).strip()
        if season and normalize_season(season) is None:
            sys.stderr.write("Seasons are spring, summer, autumn (or fall), and winter.\n")
            return 2
        with session(write=False) as (state, _crops):
            sys.stdout.write(format_season_journal(state, season or None))
        return 0
    if cmd == "log":
        return _run_log(args[1:])
    if cmd in {"new", "reset"}:
        name = " ".join(args[1:]).strip()
        if not name:
            sys.stderr.write('Usage: python3 cli.py new "Farm name"\n')
            sys.stderr.write("This starts a fresh farm in a new save slot. The current farm is kept.\n")
            return 2
        ok, message, _slot = saves.new_slot(name)
        sys.stdout.write(message + "\n")
        if ok:
            sys.stdout.write(_new_farm_line())
            sys.stdout.write(look(viewer=player))
        return 0 if ok else 1
    if cmd == "do":
        action = " ".join(args[1:]).strip()
        if (action.startswith('"') and action.endswith('"')) or (
            action.startswith("'") and action.endswith("'")
        ):
            action = action[1:-1].strip()
        if not action:
            sys.stderr.write('Usage: python3 cli.py do "water 1 2"\n')
            return 2
        return _run_do(player, action)

    # Implicit do: `python3 cli.py chop` should work like `python3 cli.py do chop`
    # and always print the result on stdout (a success or a clear refusal).
    saves.maybe_migrate_live()
    action = " ".join(args).strip()
    if (action.startswith('"') and action.endswith('"')) or (
        action.startswith("'") and action.endswith("'")
    ):
        action = action[1:-1].strip()
    if not action:
        sys.stderr.write(usage())
        sys.stderr.write(f"\nUnknown command: {cmd}\n")
        return 2
    return _run_do(player, action)


if __name__ == "__main__":
    raise SystemExit(main())
