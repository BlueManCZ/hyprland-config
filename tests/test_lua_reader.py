"""Tests for the Lua reader (the inverse of ``serialize_lua``).

These spawn the system ``lua`` interpreter to evaluate the test
configs, so the suite is skipped on environments that don't ship one.
On Hyprland 0.55+ machines (the target users for this reader) ``lua``
is always present.
"""

import functools
import shutil
from pathlib import Path

import pytest

from hyprland_config import (
    Assignment,
    Keyword,
    LuaNotFoundError,
    LuaReaderError,
    load_lua,
    parse_string,
    serialize_hyprlang,
    serialize_lua,
)
from hyprland_config._lua import serialize_lua_tree


@functools.cache
def _lua_available() -> bool:
    return any(
        shutil.which(name) is not None for name in ("lua", "lua5.5", "lua5.4", "lua5.3", "lua5.2")
    )


requires_lua = pytest.mark.skipif(not _lua_available(), reason="no lua interpreter on PATH")

pytestmark = requires_lua


def _write_lua(tmp_path: Path, code: str) -> Path:
    path = tmp_path / "config.lua"
    path.write_text(code)
    return path


def _assignments(doc) -> dict[str, str]:
    # Walk the whole tree — Lua docs nest sub-files under :class:`Source`
    # nodes (mirroring how the Hyprlang parser handles ``source = …``),
    # so iterating ``doc.lines`` alone misses anything reached via dofile.
    return {ln.full_key: ln.value for _doc, ln in doc.iter_lines() if isinstance(ln, Assignment)}


def _keywords(doc, key: str) -> list[str]:
    return [ln.value for _doc, ln in doc.iter_lines() if isinstance(ln, Keyword) and ln.key == key]


def _rules(doc, kind: str):
    from hyprland_config import Rule

    return [ln for _doc, ln in doc.iter_lines() if isinstance(ln, Rule) and ln.kind == kind]


class TestHyprland057Apis:
    def test_devices_loop_does_not_truncate_the_document(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            """
            hl.config({ general = { gaps_in = 4 } })
            for _, device in ipairs(hl.get_devices()) do
                if device.name == "tablet" then
                    hl.config({ input = { tablet = { enabled = true } } })
                end
            end
            for _, plugin in ipairs(hl.get_loaded_plugins()) do
                hl.config({ general = { gaps_in = 99 } })
            end
            hl.config({ general = { gaps_in = 6 } })
            """,
        )
        assert _assignments(load_lua(path))["general:gaps_in"] == "6"

    def test_runtime_event_callbacks_are_not_executed(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            """
            hl.on("window.minimize", function()
                hl.config({ general = { gaps_in = 99 } })
            end)
            hl.config({ general = { gaps_in = 4 } })
            """,
        )
        assert _assignments(load_lua(path))["general:gaps_in"] == "4"


class TestConfigOptions:
    def test_top_level_option(self, tmp_path: Path) -> None:
        path = _write_lua(tmp_path, "hl.config({ general = { gaps_in = 5 } })\n")
        doc = load_lua(path)
        assert _assignments(doc) == {"general:gaps_in": "5"}

    def test_nested_subsection(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.config({ decoration = { blur = { enabled = true, size = 3 } } })\n",
        )
        doc = load_lua(path)
        assert _assignments(doc) == {
            "decoration:blur:enabled": "true",
            "decoration:blur:size": "3",
        }

    def test_col_subnamespace_uses_dotted_leaf(self, tmp_path: Path) -> None:
        # Hyprlang spells these keys ``general:col.X``, not ``general:col:X``.
        # The emitter flattens them through a ``col`` Lua sub-table; the
        # reader has to recognise the convention and reconstruct the dotted form.
        path = _write_lua(
            tmp_path,
            "hl.config({ general = { col = { inactive_border = 'rgba(595959aa)' } } })\n",
        )
        doc = load_lua(path)
        assert "general:col.inactive_border" in _assignments(doc)

    def test_gradient_table_renders_as_hyprlang_string(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            """hl.config({
                general = {
                    col = {
                        active_border = {
                            colors = {'rgba(b4e718ee)', 'rgba(00ff99ee)'},
                            angle = 45,
                        },
                    },
                },
            })""",
        )
        doc = load_lua(path)
        assert (
            _assignments(doc)["general:col.active_border"] == "rgba(b4e718ee) rgba(00ff99ee) 45deg"
        )

    def test_bool_values_serialise_as_true_false(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.config({ misc = { vrr = true, vfr = false } })\n",
        )
        doc = load_lua(path)
        out = _assignments(doc)
        assert out["misc:vrr"] == "true"
        assert out["misc:vfr"] == "false"

    def test_integer_floats_collapse(self, tmp_path: Path) -> None:
        # 1.0 should come back as "1" not "1.0" — Hyprlang's parser
        # accepts both for cssgap/int but our existing parsed form is int.
        path = _write_lua(tmp_path, "hl.config({ decoration = { active_opacity = 1.0 } })\n")
        assert _assignments(load_lua(path))["decoration:active_opacity"] == "1"


class TestEditedAssignments:
    """Lua-read assignments are flat top-level lines, so ``key == full_key``.

    ``update_raw`` renders from ``key``, and migrations tell a flat
    ``general:border_size = 2`` line from a sectioned one by comparing the
    two (see ``_rewrite_line_key``). A leaf-only ``key`` on a line with no
    enclosing section drops the category on the next edit.
    """

    def test_key_holds_the_full_dotted_path(self, tmp_path: Path) -> None:
        path = _write_lua(tmp_path, "hl.config({ general = { border_size = 2 } })\n")
        line = next(ln for _doc, ln in load_lua(path).iter_lines() if isinstance(ln, Assignment))
        assert line.key == line.full_key == "general:border_size"

    def test_set_keeps_the_category_prefix(self, tmp_path: Path) -> None:
        path = _write_lua(tmp_path, "hl.config({ general = { border_size = 2 } })\n")
        doc = load_lua(path)
        doc.set("general:border_size", 10)
        assert serialize_hyprlang(doc) == "general:border_size = 10\n"

    def test_device_fields_stay_leaf_keyed(self, tmp_path: Path) -> None:
        # The device block is the one Lua-read shape that *is* sectioned —
        # its fields keep the bare leaf so the section context survives.
        path = _write_lua(tmp_path, "hl.device({ name = 'mouse', sensitivity = 0.5 })\n")
        doc = load_lua(path)
        doc.set("device:sensitivity", 0.8)
        assert serialize_hyprlang(doc) == "device {\n    name = mouse\n    sensitivity = 0.8\n}\n"


class TestDashedOptionNames:
    """Lua spells the dash in an option name as ``_``; reading maps it back."""

    def test_option_gets_its_dashes_back(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.config({ input = { touchpad = { tap_to_click = false, natural_scroll = true } } })",
        )
        assert _assignments(load_lua(path)) == {
            "input:touchpad:tap-to-click": "false",
            "input:touchpad:natural_scroll": "true",
        }

    def test_dashed_section_name(self, tmp_path: Path) -> None:
        path = _write_lua(tmp_path, "hl.config({ input_capture = { capture_modifiers = true } })\n")
        assert _assignments(load_lua(path)) == {"input-capture:capture_modifiers": "true"}

    def test_device_field(self, tmp_path: Path) -> None:
        path = _write_lua(tmp_path, "hl.device({ name = 'touchpad', tap_to_click = false })\n")
        doc = load_lua(path)
        assert "device:tap-to-click" in _assignments(doc)
        assert serialize_hyprlang(doc) == (
            "device {\n    name = touchpad\n    tap-to-click = false\n}\n"
        )

    def test_round_trip_keeps_the_lua_spelling(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path, "hl.config({ input = { touchpad = { tap_to_click = false } } })\n"
        )
        doc = load_lua(path)
        doc.set("input:touchpad:tap-to-click", True)
        out = serialize_lua(doc)
        assert "tap_to_click = true" in out
        assert "tap-to-click" not in out


class TestKeywordCalls:
    def test_env(self, tmp_path: Path) -> None:
        path = _write_lua(tmp_path, "hl.env('XCURSOR_SIZE', '24')\n")
        assert _keywords(load_lua(path), "env") == ["XCURSOR_SIZE, 24"]

    def test_monitor(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            """hl.monitor({
                output = 'DP-1',
                mode = '2560x1440@144',
                position = '0x0',
                scale = 1,
                bitdepth = 10,
            })""",
        )
        # Field order in the rendered CSV: output, mode, position, scale, then
        # remaining keys sorted alphabetically.
        assert _keywords(load_lua(path), "monitor") == ["DP-1, 2560x1440@144, 0x0, 1, bitdepth, 10"]

    def test_monitor_disabled_round_trips_to_short_form(self, tmp_path: Path) -> None:
        # ``disabled = true`` in Lua maps back to Hyprlang's
        # ``monitor = OUTPUT, disable`` short-form so line-oriented consumers
        # (hyprmod's monitor page) see the canonical legacy shape.
        path = _write_lua(tmp_path, "hl.monitor({ output = 'DP-1', disabled = true })")
        assert _keywords(load_lua(path), "monitor") == ["DP-1, disable"]

    def test_monitor_explicit_enable_reads_as_full_line(self, tmp_path: Path) -> None:
        # ``disabled = false`` is the emitter's explicit re-enable marker; the
        # reader must drop it rather than leak a spurious ``disabled, false``
        # extra into the Hyprlang line.
        path = _write_lua(
            tmp_path,
            "hl.monitor({ output = 'DP-1', mode = '2560x1440@144', "
            "position = '0x0', scale = 1, disabled = false })",
        )
        assert _keywords(load_lua(path), "monitor") == ["DP-1, 2560x1440@144, 0x0, 1"]

    def test_monitor_desc_hash_escaped(self, tmp_path: Path) -> None:
        # A literal ``#`` in the output reads back as Hyprlang's ``##`` escape,
        # so the synthesised line isn't cut short at an inline comment.
        path = _write_lua(
            tmp_path,
            "hl.monitor({ output = 'desc:Dell AW3423DW #tBwz', mode = '3440x1440@174.96Hz', "
            "position = '0x0', scale = 1 })",
        )
        assert _keywords(load_lua(path), "monitor") == [
            "desc:Dell AW3423DW ##tBwz, 3440x1440@174.96Hz, 0x0, 1"
        ]

    def test_monitor_desc_hash_escaped_in_short_form(self, tmp_path: Path) -> None:
        path = _write_lua(tmp_path, "hl.monitor({ output = 'desc:Dell #tBwz', disabled = true })")
        assert _keywords(load_lua(path), "monitor") == ["desc:Dell ##tBwz, disable"]

    def test_monitor_transform_only_reads_as_short_form(self, tmp_path: Path) -> None:
        # ``hl.monitor`` merges into the output's rule, so a lone field must
        # not come back as a full rule that resets mode, position and scale.
        path = _write_lua(tmp_path, "hl.monitor({ output = 'DP-1', transform = 1 })")
        assert _keywords(load_lua(path), "monitor") == ["DP-1, transform, 1"]

    def test_monitor_reserved_only_reads_as_addreserved(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.monitor({ output = 'DP-1', reserved = { top = 10, right = 40, bottom = 20 } })",
        )
        assert _keywords(load_lua(path), "monitor") == ["DP-1, addreserved, 10, 20, 0, 40"]

    def test_monitor_reserved_in_full_rule(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.monitor({ output = 'DP-1', mode = 'preferred', position = 'auto', scale = 1, "
            "reserved = { top = 10, left = 5 } })",
        )
        assert _keywords(load_lua(path), "monitor") == [
            "DP-1, preferred, auto, 1, reserved, 10 0 0 5"
        ]

    def test_hash_escaped_in_every_value(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.env('FOO', 'a#b')\n"
            "hl.config({ misc = { swallow_regex = '^(#kitty)$' } })\n"
            "hl.window_rule({ match = { title = 'a#b' }, float = true })\n",
        )
        doc = load_lua(path)
        assert _keywords(doc, "env") == ["FOO, a##b"]
        assert _assignments(doc) == {"misc:swallow_regex": "^(##kitty)$"}
        assert _rules(doc, "windowrule")[0].matchers == [("title", "a##b")]

    def test_bezier(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.curve('myCurve', { type = 'bezier', points = {{0.05,0.9},{0.1,1.05}} })",
        )
        assert _keywords(load_lua(path), "bezier") == ["myCurve, 0.05, 0.9, 0.1, 1.05"]

    def test_animation(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.animation({ leaf='windows', enabled=true, speed=7,"
            " bezier='easeOut', style='slide' })",
        )
        # Canonical Hyprlang booleans are ``true``/``false`` (project-wide
        # convention since v0.4.5) — not the legacy ``1``/``0``.
        assert _keywords(load_lua(path), "animation") == ["windows, true, 7, easeOut, slide"]

    def test_workspace_rule(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.workspace_rule({ workspace = 1, monitor = 'DP-1', default = true })",
        )
        assert _keywords(load_lua(path), "workspace") == ["1, default:true, monitor:DP-1"]

    def test_gesture(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.gesture({ fingers = 3, direction = 'horizontal', action = 'workspace' })",
        )
        assert _keywords(load_lua(path), "gesture") == ["3, horizontal, workspace"]

    def test_permission(self, tmp_path: Path) -> None:
        path = _write_lua(tmp_path, "hl.permission('/usr/bin/grim', 'screencopy', 'allow')")
        assert _keywords(load_lua(path), "permission") == ["/usr/bin/grim, screencopy, allow"]

    def test_unbind_reverts_to_comma_form(self, tmp_path: Path) -> None:
        # hyprmod's OverrideTracker splits the unbind value on the first
        # comma to pull ``(mods, key)`` apart. A raw passthrough of the
        # ``"SUPER + Q"`` combo string from the Lua call would defeat that,
        # so the reader has to undo the Lua-side join.
        path = _write_lua(
            tmp_path,
            "hl.unbind('SUPER + Q')\nhl.unbind('F1')\nhl.unbind('SUPER + SHIFT + mouse:272')\n",
        )
        assert _keywords(load_lua(path), "unbind") == [
            "SUPER, Q",
            ", F1",
            "SUPER SHIFT, mouse:272",
        ]

    def test_plugin_load_reverts_to_plugin_keyword(self, tmp_path: Path) -> None:
        # ``hl.plugin`` is a namespace table on the real runtime, not a
        # function — the wrapper has to mirror that shape so user calls
        # land in our recorder instead of crashing on the catch-all
        # ``__index`` (which returns a no-op function).
        path = _write_lua(
            tmp_path,
            "hl.plugin.load('/usr/lib/hyprland/hyprexpo.so')\n"
            "hl.plugin.load('/home/me/.local/share/plug.so')\n",
        )
        assert _keywords(load_lua(path), "plugin") == [
            "/usr/lib/hyprland/hyprexpo.so",
            "/home/me/.local/share/plug.so",
        ]

    def test_window_rule_with_match(self, tmp_path: Path) -> None:
        # The Lua reader builds structured Rule nodes directly — no
        # detour through a Hyprlang-stringified intermediate.
        path = _write_lua(
            tmp_path,
            "hl.window_rule({ match = { class = '^kitty$' }, float = true })",
        )
        rules = _rules(load_lua(path), "windowrule")
        assert len(rules) == 1
        assert rules[0].name == ""
        assert rules[0].enabled is True
        assert rules[0].matchers == [("class", "^kitty$")]
        assert rules[0].effects == [("float", "on")]

    def test_layer_rule(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.layer_rule({ match = { namespace = '^waybar$' }, blur = true })",
        )
        rules = _rules(load_lua(path), "layerrule")
        assert len(rules) == 1
        assert rules[0].matchers == [("namespace", "^waybar$")]
        assert rules[0].effects == [("blur", "on")]

    def test_window_rule_with_name(self, tmp_path: Path) -> None:
        # Regression test for hyprmod issue #37's Lua sibling case: a
        # named Lua rule must land as ONE Rule node with name=Ahoj,
        # not as multiple anonymous rules with ``name`` mis-parsed as
        # an effect (the bug the synthetic-token detour used to mask).
        path = _write_lua(
            tmp_path,
            "hl.window_rule({ name = 'Ahoj', match = { class = '^kitty$' }, float = true })",
        )
        rules = _rules(load_lua(path), "windowrule")
        assert len(rules) == 1
        assert rules[0].name == "Ahoj"
        assert rules[0].effects == [("float", "on")]

    def test_window_rule_disabled(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.window_rule({ name = 'Off', enabled = false, match = { class = '^x$' }, "
            "float = true })",
        )
        rules = _rules(load_lua(path), "windowrule")
        assert len(rules) == 1
        assert rules[0].name == "Off"
        assert rules[0].enabled is False


class TestBindCalls:
    def test_simple_bind(self, tmp_path: Path) -> None:
        path = _write_lua(tmp_path, "hl.bind('SUPER + Q', hl.dsp.window.close())")
        assert _keywords(load_lua(path), "bind") == ["SUPER, Q, killactive"]

    def test_bind_with_exec(self, tmp_path: Path) -> None:
        path = _write_lua(tmp_path, "hl.bind('SUPER + return', hl.dsp.exec_cmd('kitty'))")
        assert _keywords(load_lua(path), "bind") == ["SUPER, return, exec, kitty"]

    def test_bind_with_multiple_mods(self, tmp_path: Path) -> None:
        path = _write_lua(tmp_path, "hl.bind('SUPER + SHIFT + Q', hl.dsp.window.close())")
        # Hyprlang separates mods with spaces (not commas) — anything else
        # round-trips into a different bind when re-parsed.
        assert _keywords(load_lua(path), "bind") == ["SUPER SHIFT, Q, killactive"]

    def test_bind_with_flags(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.bind('XF86AudioMute', hl.dsp.exec_cmd('mute'), { locked=true, repeating=true })",
        )
        # bindel = repeating(e) + locked(l), suffix chars sorted.
        assert _keywords(load_lua(path), "bindel") == [", XF86AudioMute, exec, mute"]

    def test_bind_with_description(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.bind('SUPER + B', hl.dsp.exec_cmd('firefox'), { description='Browser' })",
        )
        assert _keywords(load_lua(path), "bindd") == ["SUPER, B, Browser, exec, firefox"]

    def test_bindm_mouse(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.bind('SUPER + mouse:272', hl.dsp.window.drag(), { mouse=true })",
        )
        # bindm without a trailing comma — Hyprland rejects ``bindm = …, movewindow,``
        # with "too many args".
        assert _keywords(load_lua(path), "bindm") == ["SUPER, mouse:272, movewindow"]

    def test_bind_movefocus(self, tmp_path: Path) -> None:
        path = _write_lua(tmp_path, "hl.bind('SUPER + left', hl.dsp.focus({ direction = 'left' }))")
        assert _keywords(load_lua(path), "bind") == ["SUPER, left, movefocus, l"]

    def test_bind_workspace_relative(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.bind('SUPER + mouse_up', hl.dsp.focus({ workspace = 'e+1' }))",
        )
        assert _keywords(load_lua(path), "bind") == ["SUPER, mouse_up, workspace, e+1"]

    def test_bind_movetoworkspace_silent(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.bind('SUPER + 2', hl.dsp.window.move({ workspace = 2, silent = true }))",
        )
        assert _keywords(load_lua(path), "bind") == ["SUPER, 2, movetoworkspacesilent, 2"]

    def test_bind_movewindow_pixel_absolute(self, tmp_path: Path) -> None:
        # Lua's ``{x, y}`` is absolute by default; Hyprlang spells that as
        # the ``exact`` prefix.
        path = _write_lua(
            tmp_path,
            "hl.bind('SUPER + Q', hl.dsp.window.move({ x = 100, y = 200 }))",
        )
        assert _keywords(load_lua(path), "bind") == ["SUPER, Q, movewindowpixel, exact 100 200"]

    def test_bind_movewindow_pixel_relative(self, tmp_path: Path) -> None:
        # ``relative = true`` switches to a pixel delta; Hyprlang's bare
        # ``X Y`` form (without ``exact``) is the relative case.
        path = _write_lua(
            tmp_path,
            "hl.bind('SUPER + Q', hl.dsp.window.move({ x = 10, y = -5, relative = true }))",
        )
        assert _keywords(load_lua(path), "bind") == ["SUPER, Q, movewindowpixel, 10 -5"]

    def test_bind_togglefloating(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.bind('SUPER + V', hl.dsp.window.float({ action = 'toggle' }))",
        )
        assert _keywords(load_lua(path), "bind") == ["SUPER, V, togglefloating"]

    def test_bind_global_shortcut(self, tmp_path: Path) -> None:
        path = _write_lua(tmp_path, "hl.bind('SUPER + period', hl.dsp.global('caelestia:emoji'))")
        assert _keywords(load_lua(path), "bind") == ["SUPER, period, global, caelestia:emoji"]

    def test_bind_namespace_as_shorthand_dispatcher(self, tmp_path: Path) -> None:
        # ``hl.dsp.workspace(N)`` is the shorthand form some hand-written
        # configs use. The wrapper has to accept both the call-form here
        # AND the dotted form (``hl.dsp.workspace.toggle_special(...)``)
        # without one breaking the other.
        path = _write_lua(
            tmp_path,
            (
                "hl.bind('SUPER + 1', hl.dsp.workspace(1))\n"
                "hl.bind('SUPER + S', hl.dsp.workspace.toggle_special('scratch'))\n"
            ),
        )
        binds = _keywords(load_lua(path), "bind")
        assert binds == [
            "SUPER, 1, workspace, 1",
            "SUPER, S, togglespecialworkspace, scratch",
        ]

    def test_for_loop_unrolled(self, tmp_path: Path) -> None:
        # The real test of running real Lua: a loop should produce N records.
        path = _write_lua(
            tmp_path,
            """
            local mainMod = 'SUPER'
            for i = 1, 3 do
                hl.bind(mainMod .. ' + ' .. i, hl.dsp.focus({ workspace = i }))
            end
            """,
        )
        binds = _keywords(load_lua(path), "bind")
        assert binds == [
            "SUPER, 1, workspace, 1",
            "SUPER, 2, workspace, 2",
            "SUPER, 3, workspace, 3",
        ]


class TestDofileChain:
    def test_dofile_follows_into_subfile(self, tmp_path: Path) -> None:
        (tmp_path / "child.lua").write_text("hl.env('A', '1')\n")
        main = tmp_path / "main.lua"
        main.write_text(f"dofile('{tmp_path / 'child.lua'}')\n")
        assert _keywords(load_lua(main), "env") == ["A, 1"]

    def test_source_name_tracks_origin_file(self, tmp_path: Path) -> None:
        # hyprmod needs to know which file each line came from so it can
        # skip its own managed sidecar when surfacing "external" entries.
        (tmp_path / "child.lua").write_text("hl.env('FROM_CHILD', '1')\n")
        main = tmp_path / "main.lua"
        main.write_text(f"hl.env('FROM_MAIN', '0')\ndofile('{tmp_path / 'child.lua'}')\n")
        doc = load_lua(main)
        by_value = {
            ln.value: ln.source_name for _, ln in doc.iter_lines() if isinstance(ln, Keyword)
        }
        assert by_value["FROM_MAIN, 0"] == str(main)
        assert by_value["FROM_CHILD, 1"] == str(tmp_path / "child.lua")

    def test_nested_dofile(self, tmp_path: Path) -> None:
        (tmp_path / "leaf.lua").write_text("hl.env('X', '1')\n")
        (tmp_path / "mid.lua").write_text(f"dofile('{tmp_path / 'leaf.lua'}')\n")
        (tmp_path / "main.lua").write_text(f"dofile('{tmp_path / 'mid.lua'}')\n")
        assert _keywords(load_lua(tmp_path / "main.lua"), "env") == ["X, 1"]

    def test_dofile_produces_source_node_with_sub_document(self, tmp_path: Path) -> None:
        # The tree shape must mirror what the Hyprlang parser produces
        # for ``source = …`` so consumers iterate either format the same
        # way. A ``dofile("child.lua")`` becomes a :class:`Source` node on
        # the parent whose ``.documents`` holds the parsed sub-Document.
        from hyprland_config import Source

        child = tmp_path / "child.lua"
        child.write_text("hl.env('A', '1')\n")
        main = tmp_path / "main.lua"
        main.write_text(f"dofile('{child}')\n")
        doc = load_lua(main)

        sources = [ln for ln in doc.lines if isinstance(ln, Source)]
        assert len(sources) == 1
        src = sources[0]
        assert src.path_str == str(child)
        assert src.resolved_paths == [child.resolve()]
        assert len(src.documents) == 1
        assert src.documents[0].path == child
        assert any(isinstance(ln, Keyword) and ln.key == "env" for ln in src.documents[0].lines)

    def test_nested_dofile_produces_nested_documents(self, tmp_path: Path) -> None:
        # Source nodes nest just like Hyprlang ``source = …`` chains:
        # main → mid → leaf becomes Source(Source(Keyword)).
        from hyprland_config import Source

        (tmp_path / "leaf.lua").write_text("hl.env('X', '1')\n")
        (tmp_path / "mid.lua").write_text(f"dofile('{tmp_path / 'leaf.lua'}')\n")
        (tmp_path / "main.lua").write_text(f"dofile('{tmp_path / 'mid.lua'}')\n")
        doc = load_lua(tmp_path / "main.lua")

        mid_src = next(ln for ln in doc.lines if isinstance(ln, Source))
        mid_doc = mid_src.documents[0]
        leaf_src = next(ln for ln in mid_doc.lines if isinstance(ln, Source))
        leaf_doc = leaf_src.documents[0]
        assert leaf_doc.path == (tmp_path / "leaf.lua")
        assert any(isinstance(ln, Keyword) and ln.value == "X, 1" for ln in leaf_doc.lines)

    def test_dofile_failure_does_not_abort_parent(self, tmp_path: Path) -> None:
        # A missing sub-file shouldn't take the whole read down — Hyprland
        # itself logs the error and continues, and we want the same UX.
        main = tmp_path / "main.lua"
        main.write_text(
            f"hl.env('A', '1')\ndofile('{tmp_path / 'missing.lua'}')\nhl.env('B', '2')\n"
        )
        assert _keywords(load_lua(main), "env") == ["A, 1", "B, 2"]


class TestRequireChain:
    """``require()`` sub-files read back like ``dofile()`` ones.

    The migrator emits ``require("modules.monitors")`` (the form Hyprland's
    autoreload watches), so the reader has to resolve module names the way
    Hyprland does — against the main config file's directory via
    ``package.path`` — and surface the same Source-node tree.
    """

    def test_require_follows_into_subfile(self, tmp_path: Path) -> None:
        (tmp_path / "child.lua").write_text("hl.env('FROM_CHILD', '1')\n")
        main = tmp_path / "main.lua"
        main.write_text("require('child')\n")
        doc = load_lua(main)
        assert _keywords(doc, "env") == ["FROM_CHILD, 1"]
        # The recorded origin is the resolved file, not the main config.
        source_names = {ln.source_name for _, ln in doc.iter_lines() if isinstance(ln, Keyword)}
        assert str(tmp_path / "child.lua") in source_names

    def test_require_dotted_module_resolves_subdir(self, tmp_path: Path) -> None:
        (tmp_path / "modules").mkdir()
        (tmp_path / "modules" / "monitors.lua").write_text("hl.env('FROM_SUBDIR', '1')\n")
        main = tmp_path / "main.lua"
        main.write_text("require('modules.monitors')\n")
        assert _keywords(load_lua(main), "env") == ["FROM_SUBDIR, 1"]

    def test_nested_require_resolves_against_config_root(self, tmp_path: Path) -> None:
        # a.lua's require must resolve against the main file's dir (the config
        # root), exactly like Hyprland — not relative to a.lua's own dir. If
        # it resolved file-relative, "sub.b" would miss and FROM_B vanish.
        sub = tmp_path / "sub"
        sub.mkdir()
        (sub / "b.lua").write_text("hl.env('FROM_B', '1')\n")
        (sub / "a.lua").write_text("require('sub.b')\nhl.env('FROM_A', '1')\n")
        main = tmp_path / "main.lua"
        main.write_text("require('sub.a')\n")
        assert _keywords(load_lua(main), "env") == ["FROM_B, 1", "FROM_A, 1"]

    def test_require_resolves_hyphenated_dropin_name(self, tmp_path: Path) -> None:
        # Migrated `.conf.d` drop-ins keep names like `00-monitors`; require
        # treats the module name as a path, not a Lua identifier, so leading
        # digits and hyphens resolve fine.
        (tmp_path / "hyprland").mkdir()
        (tmp_path / "hyprland" / "00-monitors.lua").write_text("hl.env('FROM_DROPIN', '1')\n")
        main = tmp_path / "main.lua"
        main.write_text("require('hyprland.00-monitors')\n")
        assert _keywords(load_lua(main), "env") == ["FROM_DROPIN, 1"]

    def test_require_resolves_package_init_lua(self, tmp_path: Path) -> None:
        # The second package.path template, "<root>/?/init.lua", lets a
        # require name a directory package.
        (tmp_path / "theme").mkdir()
        (tmp_path / "theme" / "init.lua").write_text("hl.env('FROM_INIT', '1')\n")
        main = tmp_path / "main.lua"
        main.write_text("require('theme')\n")
        assert _keywords(load_lua(main), "env") == ["FROM_INIT, 1"]

    def test_require_produces_source_node_with_sub_document(self, tmp_path: Path) -> None:
        from hyprland_config import Source

        child = tmp_path / "child.lua"
        child.write_text("hl.env('A', '1')\n")
        main = tmp_path / "main.lua"
        main.write_text("require('child')\n")
        doc = load_lua(main)
        sources = [ln for ln in doc.lines if isinstance(ln, Source)]
        assert len(sources) == 1
        assert sources[0].documents[0].path == child


class TestExcludeSourcesOnLuaDocument:
    """``exclude_sources`` must work on flat Lua-derived Documents.

    The Lua reader merges ``dofile`` chains inline (no :class:`Source`
    nodes wrap sub-files), so Source-level exclusion alone misses them.
    hyprmod's "what would this value be without our managed sidecar?"
    flow (``HyprlandState.get_fallback_value``) relies on this — without
    it, removing an override in the GUI falls back to the schema default
    instead of the value the user actually has in their main config.
    """

    def test_get_excludes_lines_from_named_sub_file(self, tmp_path: Path) -> None:
        child = tmp_path / "child.lua"
        child.write_text("hl.config({ general = { gaps_out = 10 } })\n")
        main = tmp_path / "main.lua"
        main.write_text(f"hl.config({{ general = {{ gaps_out = 5 }} }})\ndofile('{child}')\n")
        doc = load_lua(main)
        # Without exclusion, the child (later in evaluation order) wins.
        assert doc.get("general:gaps_out") == "10"
        # Excluding the child file recovers the parent's value — the
        # "what would this be without our sidecar?" semantics hyprmod
        # uses for fallback resolution.
        assert doc.get("general:gaps_out", exclude_sources=frozenset({child.resolve()})) == "5"

    def test_get_returns_default_when_all_sources_excluded(self, tmp_path: Path) -> None:
        child = tmp_path / "child.lua"
        child.write_text("hl.config({ general = { gaps_out = 10 } })\n")
        main = tmp_path / "main.lua"
        main.write_text(f"dofile('{child}')\n")
        doc = load_lua(main)
        excluded = frozenset({child.resolve()})
        assert doc.get("general:gaps_out", exclude_sources=excluded) is None

    def test_get_unchanged_when_excluded_path_unrelated(self, tmp_path: Path) -> None:
        child = tmp_path / "child.lua"
        child.write_text("hl.config({ general = { gaps_out = 10 } })\n")
        main = tmp_path / "main.lua"
        main.write_text(f"dofile('{child}')\n")
        doc = load_lua(main)
        unrelated = frozenset({(tmp_path / "nothing.lua").resolve()})
        # An exclude_sources entry that matches no line should be a no-op.
        assert doc.get("general:gaps_out", exclude_sources=unrelated) == "10"

    def test_find_all_respects_exclude_sources(self, tmp_path: Path) -> None:
        # Repeated keywords (env / bind / monitor) flow through
        # ``find_all`` rather than ``get``; same exclude semantics.
        child = tmp_path / "child.lua"
        child.write_text("hl.env('FROM_CHILD', '1')\n")
        main = tmp_path / "main.lua"
        main.write_text(f"hl.env('FROM_MAIN', '0')\ndofile('{child}')\n")
        doc = load_lua(main)
        values = [
            ln.value for ln in doc.find_all("env", exclude_sources=frozenset({child.resolve()}))
        ]
        assert values == ["FROM_MAIN, 0"]


class TestErrors:
    def test_missing_interpreter(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        path = _write_lua(tmp_path, "hl.config({ general = { gaps_in = 5 } })\n")
        monkeypatch.delenv("HYPRLAND_CONFIG_LUA", raising=False)
        monkeypatch.setenv("PATH", str(tmp_path))
        with pytest.raises(LuaNotFoundError):
            load_lua(path)

    def test_missing_file(self, tmp_path: Path) -> None:
        with pytest.raises(LuaReaderError, match="lua failed to load"):
            load_lua(tmp_path / "does_not_exist.lua")

    def test_missing_require_ignored(self, tmp_path: Path) -> None:
        src = 'require("missing_module")\nhl.config({ general = { gaps_in = 5 } })\n'
        doc = load_lua(_write_lua(tmp_path, src))
        assert _assignments(doc) == {"general:gaps_in": "5"}
        assert any("missing_module" in warning for warning in doc.read_warnings)

    def test_error_cutting_the_file_short_is_reported(self, tmp_path: Path) -> None:
        # The read keeps what ran before the error, but the rest of the file
        # is gone from the document, and a save would drop it from disk too.
        src = 'hl.config({ general = { gaps_in = 5 } })\nerror("boom")\n'
        doc = load_lua(_write_lua(tmp_path, src))
        assert _assignments(doc) == {"general:gaps_in": "5"}
        assert any("boom" in warning for warning in doc.read_warnings)

    def test_failed_callback_is_reported(self, tmp_path: Path) -> None:
        src = 'hl.on("hyprland.start", function() error("boom") end)\n'
        doc = load_lua(_write_lua(tmp_path, src))
        assert any("boom" in warning for warning in doc.read_warnings)

    def test_clean_config_has_no_warnings(self, tmp_path: Path) -> None:
        doc = load_lua(_write_lua(tmp_path, "hl.config({ general = { gaps_in = 5 } })\n"))
        assert doc.read_warnings == []

    def test_save_refuses_a_partly_read_config(self, tmp_path: Path) -> None:
        # Saving re-serializes the whole file from the document, which lost
        # everything after the error; writing it would drop that from disk.
        src = (
            "hl.config({ general = { gaps_in = 5 } })\n"
            'error("boom")\n'
            "hl.config({ general = { gaps_out = 20 } })\n"
        )
        path = _write_lua(tmp_path, src)
        doc = load_lua(path)
        doc.set("general:border_size", 3)
        with pytest.raises(LuaReaderError, match="boom"):
            doc.save()
        assert path.read_text() == src

    def test_save_force_writes_anyway(self, tmp_path: Path) -> None:
        path = _write_lua(tmp_path, 'hl.config({ general = { gaps_in = 5 } })\nerror("boom")\n')
        doc = load_lua(path)
        doc.set("general:border_size", 3)
        doc.save(force=True)
        assert "border_size = 3" in path.read_text()

    def test_unmodified_partial_read_saves_nothing(self, tmp_path: Path) -> None:
        path = _write_lua(tmp_path, 'error("boom")\n')
        load_lua(path).save()  # nothing dirty, nothing written, no error

    def test_plugin_namespace_ignored(self, tmp_path: Path) -> None:
        src = (
            "hl.plugin.hyprbars.bar_height = 20\n"  # unguarded nested write
            "local c = hl.plugin.hyprexpo.columns\n"  # unguarded nested read
            "hl.plugin.hyprtrails.config().color = 1\n"  # call on plugin field
            "if hl.plugin.some_plugin then\n"
            "    hl.plugin.some_plugin.some_setting = 1\n"
            "end\n"
            "hl.config({ general = { gaps_in = 5 } })\n"
        )
        doc = load_lua(_write_lua(tmp_path, src))
        assert _assignments(doc) == {"general:gaps_in": "5"}

    def test_plugin_load_still_records(self, tmp_path: Path) -> None:
        src = (
            'hl.plugin.load("/usr/lib/hyprland/libhyprbars.so")\n'
            "hl.plugin.hyprbars.bar_height = 20\n"
        )
        doc = load_lua(_write_lua(tmp_path, src))
        plugins = [ln.value for ln in doc.find_all("plugin")]
        assert plugins == ["/usr/lib/hyprland/libhyprbars.so"]

    def test_syntax_error_surfaces(self, tmp_path: Path) -> None:
        path = _write_lua(tmp_path, "this is not valid lua {{{\n")
        with pytest.raises(LuaReaderError):
            load_lua(path)

    def test_config_printing_does_not_break_the_read(self, tmp_path: Path) -> None:
        # Records used to share stdout with the config, so one print landed
        # between two of them and failed the JSON parse for the whole file.
        src = 'print("hello from the config")\nhl.config({ general = { gaps_in = 5 } })\n'
        doc = load_lua(_write_lua(tmp_path, src))
        assert _assignments(doc) == {"general:gaps_in": "5"}

    def test_output_of_a_spawned_command_is_ignored(self, tmp_path: Path) -> None:
        # Same collision one level down: a config that starts something at
        # load time hands that process our stdout too.
        src = 'os.execute("echo started")\nhl.config({ general = { gaps_in = 5 } })\n'
        doc = load_lua(_write_lua(tmp_path, src))
        assert _assignments(doc) == {"general:gaps_in": "5"}

    def test_config_exiting_early_is_reported(self, tmp_path: Path) -> None:
        # No records get written, and an empty Document would read as a
        # config with nothing in it, which a later save would make true.
        path = _write_lua(tmp_path, "hl.config({ general = { gaps_in = 5 } })\nos.exit(0)\n")
        with pytest.raises(LuaReaderError, match="produced no records"):
            load_lua(path)


class TestGroupAndPassDispatcherReads:
    """The Lua forms whose Hyprlang name is not a straight rename.

    ``group_aware`` and ``on_current_monitor`` are the ones that matter:
    both hang off a call the reader already recognised, so ignoring them
    silently downgraded the bind to ``movewindow`` / ``workspace``.
    """

    def test_movewindoworgroup(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.bind('SUPER + h', hl.dsp.window.move({ direction = 'left', group_aware = true }))",
        )
        assert _keywords(load_lua(path), "bind") == ["SUPER, h, movewindoworgroup, l"]

    def test_focusworkspaceoncurrentmonitor(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.bind('SUPER + 1', hl.dsp.focus({ workspace = 1, on_current_monitor = true }))",
        )
        assert _keywords(load_lua(path), "bind") == ["SUPER, 1, focusworkspaceoncurrentmonitor, 1"]

    def test_movegroupwindow_backward(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path, "hl.bind('SUPER + b', hl.dsp.group.move_window({ forward = false }))"
        )
        assert _keywords(load_lua(path), "bind") == ["SUPER, b, movegroupwindow, b"]

    def test_movegroupwindow_no_args_is_forward(self, tmp_path: Path) -> None:
        path = _write_lua(tmp_path, "hl.bind('SUPER + n', hl.dsp.group.move_window())")
        assert _keywords(load_lua(path), "bind") == ["SUPER, n, movegroupwindow, f"]

    def test_execr(self, tmp_path: Path) -> None:
        path = _write_lua(tmp_path, "hl.bind('SUPER + e', hl.dsp.exec_raw('kitty'))")
        assert _keywords(load_lua(path), "bind") == ["SUPER, e, execr, kitty"]

    def test_pass(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path, "hl.bind('SUPER + p', hl.dsp.pass({ window = 'class:^(discord)$' }))"
        )
        assert _keywords(load_lua(path), "bind") == ["SUPER, p, pass, class:^(discord)$"]

    def test_send_shortcut(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.bind('SUPER + m', hl.dsp.send_shortcut("
            "{ mods = 'CTRL SHIFT', key = 'M', window = 'class:vesktop' }))",
        )
        assert _keywords(load_lua(path), "bind") == [
            "SUPER, m, sendshortcut, CTRL SHIFT, M, class:vesktop"
        ]

    def test_send_shortcut_to_the_active_window(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path, "hl.bind('SUPER + c', hl.dsp.send_shortcut({ mods = 'CTRL', key = 'C' }))"
        )
        assert _keywords(load_lua(path), "bind") == ["SUPER, c, sendshortcut, CTRL, C,"]

    def test_send_key_state(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.bind('SUPER + F1', hl.dsp.send_key_state("
            "{ mods = '', key = 'F12', state = 'down', window = 'class:obs' }))",
        )
        assert _keywords(load_lua(path), "bind") == [
            "SUPER, F1, sendkeystate, , F12, down, class:obs"
        ]

    def test_swapactiveworkspaces(self, tmp_path: Path) -> None:
        path = _write_lua(
            tmp_path,
            "hl.bind('SUPER + s', hl.dsp.workspace.swap_monitors("
            "{ monitor1 = 'DP-1', monitor2 = 'DP-2' }))",
        )
        assert _keywords(load_lua(path), "bind") == ["SUPER, s, swapactiveworkspaces, DP-1 DP-2"]

    @pytest.mark.parametrize(
        ("call", "action", "expected"),
        [
            ("group.lock", "on", "lockgroups, lock"),
            ("group.lock", "off", "lockgroups, unlock"),
            ("group.lock", "toggle", "lockgroups, toggle"),
            ("group.lock_active", "on", "lockactivegroup, lock"),
            ("group.lock_active", "off", "lockactivegroup, unlock"),
            ("window.deny_from_group", "on", "denywindowfromgroup, on"),
            ("window.deny_from_group", "off", "denywindowfromgroup, off"),
        ],
    )
    def test_toggle_dispatchers(
        self, tmp_path: Path, call: str, action: str, expected: str
    ) -> None:
        path = _write_lua(
            tmp_path, f"hl.bind('SUPER + g', hl.dsp.{call}({{ action = '{action}' }}))"
        )
        assert _keywords(load_lua(path), "bind") == [f"SUPER, g, {expected}"]


class TestModeCarryingDispatcherReads:
    """The mode a Lua call carries has to come back as a Hyprlang arg.

    https://github.com/BlueManCZ/hyprmod/issues/86
    """

    @pytest.mark.parametrize(
        ("call", "expected"),
        [
            ("hl.dsp.window.fullscreen()", "SUPER, F, fullscreen"),
            ("hl.dsp.window.fullscreen({ mode = 'maximized' })", "SUPER, F, fullscreen, 1"),
            (
                "hl.dsp.window.fullscreen({ mode = 'maximized', action = 'set' })",
                "SUPER, F, fullscreen, 1 set",
            ),
            # An action needs a mode in front of it to land in the second
            # position Hyprlang reads it from.
            ("hl.dsp.window.fullscreen({ action = 'unset' })", "SUPER, F, fullscreen, 0 unset"),
            ("hl.dsp.window.cycle_next()", "SUPER, F, cyclenext"),
            (
                "hl.dsp.window.cycle_next({ next = false, tiled = true })",
                "SUPER, F, cyclenext, prev tiled",
            ),
            ("hl.dsp.window.swap({ next = true })", "SUPER, F, swapnext"),
            ("hl.dsp.window.swap({ prev = true })", "SUPER, F, swapnext, prev"),
        ],
    )
    def test_mode_survives_the_read(self, tmp_path: Path, call: str, expected: str) -> None:
        path = _write_lua(tmp_path, f"hl.bind('SUPER + F', {call})")
        assert _keywords(load_lua(path), "bind") == [expected]


class TestRoundTripWithEmitter:
    """``parse_string`` → ``serialize_lua`` → ``load_lua`` keeps the
    same option set."""

    @staticmethod
    def _via_lua(src: str, tmp_path: Path):
        emitted = serialize_lua(parse_string(src))
        path = tmp_path / "rt.lua"
        path.write_text(emitted)
        return load_lua(path)

    def test_round_trip_options(self, tmp_path: Path) -> None:
        src = (
            "general:gaps_in = 5\n"
            "decoration:rounding = 10\n"
            "decoration:blur:size = 3\n"
            "misc:vrr = true\n"
        )
        doc = self._via_lua(src, tmp_path)
        assert _assignments(doc) == {
            "general:gaps_in": "5",
            "decoration:rounding": "10",
            "decoration:blur:size": "3",
            "misc:vrr": "true",
        }

    def test_round_trip_env_and_bezier_and_animation(self, tmp_path: Path) -> None:
        src = (
            "env = XCURSOR_SIZE, 24\n"
            "bezier = easeOut, 0.05, 0.9, 0.1, 1.05\n"
            "animation = windows, 1, 7, easeOut, slide\n"
        )
        doc = self._via_lua(src, tmp_path)
        assert _keywords(doc, "env") == ["XCURSOR_SIZE, 24"]
        assert _keywords(doc, "bezier") == ["easeOut, 0.05, 0.9, 0.1, 1.05"]
        # Round-trip normalises the legacy ``1`` to the canonical ``true``.
        assert _keywords(doc, "animation") == ["windows, true, 7, easeOut, slide"]

    def test_round_trip_monitor_short_forms(self, tmp_path: Path) -> None:
        src = (
            "monitor = DP-1, 2560x1440@144, 0x0, 1\n"
            "monitor = DP-1, transform, 1\n"
            "monitor = DP-1, addreserved, 10, 20, 30, 40\n"
            "monitor = DP-2, disable\n"
        )
        assert _keywords(self._via_lua(src, tmp_path), "monitor") == [
            ln.split(" = ", 1)[1] for ln in src.splitlines()
        ]

    def test_round_trip_monitorv2_block(self, tmp_path: Path) -> None:
        src = "monitorv2 {\n    output = DP-1\n    mode = 1920x1080@60\n    transform = 1\n}\n"
        assert _keywords(self._via_lua(src, tmp_path), "monitor") == [
            "DP-1, 1920x1080@60, auto, 1, transform, 1"
        ]

    def test_round_trip_literal_hash(self, tmp_path: Path) -> None:
        src = "env = FOO, a##b\nexec-once = echo ####\n"
        doc = self._via_lua(src, tmp_path)
        assert _keywords(doc, "env") == ["FOO, a##b"]
        assert _keywords(doc, "exec-once") == ["echo ####"]
        # And back out to Lua unchanged.
        assert 'hl.env("FOO", "a#b")' in serialize_lua(doc)
        assert 'hl.exec_cmd("echo ##")' in serialize_lua(doc)

    def test_round_trip_gap_table(self, tmp_path: Path) -> None:
        doc = self._via_lua("general:gaps_out = 5,10,15,20\n", tmp_path)
        assert _assignments(doc) == {"general:gaps_out": "5,10,15,20"}

    def test_round_trip_monitor_desc_with_hash(self, tmp_path: Path) -> None:
        line = "desc:Dell AW3423DW ##tBwz, 3440x1440@174.96Hz, 1440x520, 1, bitdepth, 10"
        doc = self._via_lua(f"monitor = {line}\n", tmp_path)
        assert _keywords(doc, "monitor") == [line]
        # The synthesised Hyprlang text parses back to the same full line.
        assert _keywords(parse_string(serialize_hyprlang(doc)), "monitor") == [line]

    def test_round_trip_group_and_pass_dispatchers(self, tmp_path: Path) -> None:
        src = (
            "bind = SUPER, h, movewindoworgroup, l\n"
            "bind = SUPER, b, movegroupwindow, b\n"
            "bind = SUPER, e, execr, kitty\n"
            "bind = SUPER, 1, focusworkspaceoncurrentmonitor, 1\n"
            "bind = ALT, grave, focusurgentorlast\n"
            "bind = SUPER, p, pass, class:^(discord)$\n"
            "bind = SUPER, s, swapactiveworkspaces, DP-1 DP-2\n"
            "bind = SUPER, g, lockgroups, unlock\n"
            "bind = SUPER, k, lockactivegroup, toggle\n"
            "bind = SUPER, d, denywindowfromgroup, on\n"
            "bind = SUPER, F, fullscreen, 1 set\n"
            "bind = ALT, Tab, cyclenext, prev tiled\n"
            "bind = SUPER, Tab, swapnext, prev\n"
        )
        assert _keywords(self._via_lua(src, tmp_path), "bind") == [
            ln.split(" = ", 1)[1] for ln in src.splitlines()
        ]

    def test_round_trip_exec_and_exec_shutdown(self, tmp_path: Path) -> None:
        # The three exec keywords carry distinct semantics that survive the
        # round-trip: ``exec`` lands at top-level (re-runs on every reload
        # via file re-evaluation); ``exec-once`` nests in an
        # ``hl.on("hyprland.start", …)`` block (fires once at session
        # startup); ``exec-shutdown`` nests in the matching shutdown block.
        src = "exec = waybar\nexec-once = nm-applet\nexec-shutdown = sync\n"
        doc = self._via_lua(src, tmp_path)
        assert _keywords(doc, "exec") == ["waybar"]
        assert _keywords(doc, "exec-once") == ["nm-applet"]
        assert _keywords(doc, "exec-shutdown") == ["sync"]

    def test_round_trip_multi_file_tree(self, tmp_path: Path) -> None:
        (tmp_path / "binds.conf").write_text(
            "bind = SUPER, Q, killactive,\nbind = SUPER, return, exec, kitty\n"
        )
        (tmp_path / "general.conf").write_text("general:gaps_in = 5\nmisc:vrr = 1\n")
        main = tmp_path / "hyprland.conf"
        main.write_text(
            f"source = {tmp_path / 'binds.conf'}\nsource = {tmp_path / 'general.conf'}\n"
        )
        from hyprland_config import load

        tree = serialize_lua_tree(load(main))
        # Write the emitted files to their natural paths next to the .conf.
        for entry in tree:
            entry.path.write_text(entry.content)

        doc = load_lua(main.with_suffix(".lua"))
        assert _keywords(doc, "bind")[:2] == [
            "SUPER, Q, killactive",
            "SUPER, return, exec, kitty",
        ]
        assert _assignments(doc)["general:gaps_in"] == "5"
