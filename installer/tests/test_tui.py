"""Drive the real TUI headlessly."""
import asyncio

from textual.widgets import OptionList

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


def test_nineteen_questions_and_install_refused_when_incomplete():
    async def go():
        app = Zeta()
        async with app.run_test(size=(100, 50)) as pilot:
            await open_menu(pilot, app)
            assert len(app.q) == 19
            assert len(app.screen.query("ListItem")) == 21          # 19 questions + Install + Quit
            assert not app.screen.query("#row-distro_name")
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
            assert "Keyboard layout: English (US) - us" in text_of(app.screen.query_one("#info-text"))
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, Ask)
            await pilot.press(*"bepo", "enter")                      # type to filter, Enter picks
            await pilot.pause()
            assert app.cfg["keymap"] == "fr-bepo"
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


def test_long_lists_are_complete_and_filtered_by_typing():
    async def go():
        app = Zeta()
        async with app.run_test(size=(100, 50)) as pilot:
            await open_menu(pilot, app)
            app.screen.ask("timezone")
            await pilot.pause()
            ask = app.screen
            assert isinstance(ask, Ask) and ask.query_one(OptionList).option_count > 400
            await pilot.press(*"montr")
            await pilot.pause()
            ol = ask.query_one(OptionList)
            assert [ol.get_option_at_index(i).id for i in range(ol.option_count)] == ["America/Montreal"]
            await pilot.press("enter")
            await pilot.pause()
            assert app.cfg["timezone"] == "America/Montreal"
            app.screen.ask("language")
            await pilot.pause()
            await pilot.press(*"french (belg", "down", "up", "enter")
            await pilot.pause()
            assert app.cfg["language"] == "fr_BE.UTF-8"
    run(go())


def test_the_installer_detects_what_the_zeta_kernel_needs(monkeypatch):
    from zeta_installer import kernel_repo
    monkeypatch.setattr(kernel_repo, "published", lambda: True)
    monkeypatch.setattr(kernel_repo, "ldso_help", lambda: "  x86-64-v3 (supported, searched)\n")
    monkeypatch.setattr(kernel_repo, "live_secure_boot", lambda: True)
    app = Zeta()
    assert app.cfg["kernel"] == "zeta" and app.cfg["cpu_v3"] is True and app.cfg["secure_boot"] is True
    assert len(app.cfg["mok_password"]) == 8
    monkeypatch.setattr(kernel_repo, "ldso_help", lambda: "  x86-64-v2 (supported, searched)\n")
    assert Zeta().cfg["kernel"] == "fedora"


def test_the_last_screen_shows_the_mok_password():
    from zeta_installer.app import mok_notice
    cfg = {"kernel": "zeta", "secure_boot": True, "mok_password": "48151623"}
    text = mok_notice(cfg)
    assert "48151623" in text and "Enroll MOK" in text
    assert mok_notice(dict(cfg, secure_boot=False)) == ""
    assert mok_notice(dict(cfg, kernel="fedora")) == ""


def test_the_installer_detects_the_nvidia_gpu(monkeypatch):
    from zeta_installer import gpu
    monkeypatch.setattr(gpu, "nvidia_ids", lambda *a: ["2684"])
    assert Zeta().cfg["nvidia"] == "open"
    monkeypatch.setattr(gpu, "nvidia_ids", lambda *a: ["1180"])
    c = Zeta().cfg
    assert c["nvidia"] is None and c["nvidia_seen"]
    monkeypatch.setattr(gpu, "nvidia_ids", lambda *a: [])
    assert Zeta().cfg["nvidia"] is None and not Zeta().cfg["nvidia_seen"]
    monkeypatch.setattr(gpu, "nvidia_ids", lambda *a: None)
    assert Zeta().cfg["nvidia_unread"]
