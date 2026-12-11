"""Drive the real TUI headlessly."""
import asyncio

from zeta_installer.app import Ask, Menu, Run, Zeta


def run(coro):
    return asyncio.run(coro)


async def open_menu(pilot, app):
    for _ in range(60):
        await pilot.pause(0.1)
        if isinstance(app.screen, Menu) and app.screen.query("#menu Label"):
            await pilot.pause(0.1)
            return
    raise AssertionError("menu never opened")


def text_of(widget) -> str:
    return str(widget.render())


def test_twenty_questions_and_install_refused_when_incomplete():
    async def go():
        app = Zeta()
        async with app.run_test(size=(100, 50)) as pilot:
            await open_menu(pilot, app)
            assert len(app.q) == 20
            assert len(app.screen.query("ListItem")) == 22          # 20 questions + Install + Quit
            assert text_of(app.screen.query_one("#row-network")).startswith("> ")
            assert "Internet connection: Automatic" in text_of(app.screen.query_one("#info-text"))
            await pilot.press("i")
            await pilot.pause()
            assert isinstance(app.screen, Menu)                     # refused: no disk, no user
    run(go())


def test_answer_by_keyboard_then_dry_run_install():
    async def go():
        app = Zeta()
        async with app.run_test(size=(100, 50)) as pilot:
            await open_menu(pilot, app)
            await pilot.press("down")                               # second entry: keyboard layout
            await pilot.pause()
            assert "Keyboard layout: US" in text_of(app.screen.query_one("#info-text"))
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, Ask)
            await pilot.press("down", "enter")
            await pilot.pause()
            assert app.cfg["keymap"] == "uk"
            app.cfg.update(disk="/dev/vda", desktop="gnome")
            app.screen.ask("username")
            await pilot.pause()
            await pilot.press(*"ana", "enter")
            await pilot.pause()
            await pilot.press(*"pw", "enter")
            await pilot.pause()
            await pilot.press(*"pw", "enter")
            await pilot.pause()
            assert (app.cfg["username"], app.cfg["password"]) == ("ana", "pw")
            await pilot.press("i")
            await pilot.pause()
            await pilot.press("enter")                              # default answer is "no"
            await pilot.pause()
            assert isinstance(app.screen, Menu)
            await pilot.press("i")
            await pilot.pause()
            await pilot.press("down", "enter")
            for _ in range(40):
                await pilot.pause(0.1)
                if isinstance(app.screen, Run) and app.screen.finished:
                    break
            assert isinstance(app.screen, Run) and app.screen.finished
            text = "\n".join(str(line.text) for line in app.screen.query_one("#log").lines)
            assert "@gnome-desktop" in text and "Dry run finished" in text
            assert "pw\n" not in text
    run(go())


def test_search_jumps_to_an_entry():
    async def go():
        app = Zeta()
        async with app.run_test(size=(100, 50)) as pilot:
            await open_menu(pilot, app)
            await pilot.press("slash")
            await pilot.pause()
            await pilot.press(*"desk", "enter")
            await pilot.pause()
            assert app.screen.current() == "desktop"
    run(go())


def test_logo_choice_and_black_on_white():
    async def go():
        app = Zeta()
        async with app.run_test(size=(100, 50)) as pilot:
            await open_menu(pilot, app)
            assert app.screen.styles.background.hex.lower().startswith("#000000")
            app.screen.ask("logo")
            await pilot.pause()
            await pilot.press("down")
            await pilot.pause()
            assert "Z E T A" in text_of(app.screen.query_one("#preview"))
            await pilot.press("enter")
            await pilot.pause()
            assert app.cfg["logo"] == "scythe-large"
            app.cfg["theme"] = "light"
            app.refresh_css()
            await pilot.pause()
            assert app.screen.styles.background.hex.lower().startswith("#ffffff")
    run(go())
