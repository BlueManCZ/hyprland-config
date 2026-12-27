# Changelog

All notable changes to hyprland-config will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- `normalize_gradient_string()` turns a `0X` color prefix into `0x`. It used to add a second prefix (`0x0XFF112233`), which no longer parsed.

## [0.9.22] - 2026-12-24

### Added

- `LuaNotFoundError`, a subclass of `LuaReaderError` raised when no `lua` interpreter is installed, so callers can tell a missing package from a broken config. https://github.com/BlueManCZ/hyprmod/issues/131

## [0.9.21] - 2026-11-14

### Added

- The `sendshortcut` and `sendkeystate` dispatchers translate to `hl.dsp.send_shortcut` and `hl.dsp.send_key_state`, and read back. They used to land in the manual-conversion block, so migrating a config dropped binds like `bind = SUPER, M, sendshortcut, CTRL SHIFT, M, class:vesktop`.

### Changed

- `Document.save()` raises `LuaReaderError` when the document has `read_warnings`. The read stopped early, so saving would drop the rest of the config from disk. Pass `force=True` to save anyway.

### Fixed

- Options with a dash in their name (`input:touchpad:tap-to-click`, `input:touchpad:tap-and-drag`, the `input-capture:` section) now use Hyprland's Lua spelling (`tap_to_click`) in `hl.config` and `hl.device`. Live-apply failed with `unknown config key`. Reading a Lua config maps them back to the dashed key. https://github.com/BlueManCZ/hyprmod/issues/102
- Hyprlang's `##` escape is now written to Lua as a literal `#` in every value, so a `desc:` output with a `#` (some EDID serials start with one) matches its monitor. Reading a Lua config escapes it again. https://github.com/BlueManCZ/hyprland-monitors/issues/3
- An empty value Hyprland's Lua API rejects (`input:accel_profile`, `input:scroll_method`, `input:touchpad:tap_button_map`, and number, gradient or font-weight options) is left out of a saved Lua config, giving the default. `keyword_to_lua` raises `ValueError` for it. https://github.com/BlueManCZ/hyprmod/issues/108
- Gap options with per-side values (`gaps_out = 5,10,15,20`) emit the `{top, right, bottom, left}` table Lua expects, not a string.
- The `monitor` short forms `disabled`, `transform` and `addreserved` emit valid `hl.monitor` calls, and read back from Lua as the same short forms.
- A `monitorv2 { … }` block emits `hl.monitor`, not `hl.config({ monitorv2 = … })`.
- `keyword_to_lua("device[NAME]:FIELD", …)` (or `device:NAME:FIELD`) emits `hl.device`. `hl.config` has no `device` table.
- `parse_version()` ignores a suffix (`0.57.0-dev`, `v0.57.0-12-gabc1234`). It returned `()`, so `serialize_hyprlang` wrote pre-0.53 window rules for a Hyprland built between tags.

## [0.9.20] - 2026-11-10

### Added

- `Document.read_warnings` lists the errors a Lua config raised while being read. The reader catches them and returns what ran, so an error at the top level of a file used to leave a silently truncated document — and a later `save()` of that file would drop the rest from disk.

### Fixed

- A Lua config that iterates a query result no longer loses everything after the loop. The reader stubbed unknown `hl.*` calls to return `nil`, so `ipairs(hl.get_devices())` raised and the rest of the file was dropped. The list getters (`hl.get_devices()`, `hl.get_monitors()`, `hl.get_windows()`, `hl.get_loaded_plugins()`, …) now return empty lists.
- Runtime `hl.on` callbacks (`window.open`, `config.reloaded`, …) are no longer run while reading. An `hl.config` inside one overwrote the static value, and an `hl.exec_cmd` became an `exec` line. Only `hyprland.start` and `hyprland.shutdown` callbacks are read.
- The Hyprland 0.57 boolean window-rule effects `no_glow`, `no_wobble`, `no_xdg_drags`, `no_auto_hdr` and `confine_pointer` get a value when emitted (`on` in Hyprlang, `true` in Lua). An empty value was rejected.

## [0.9.19] - 2026-10-07

### Fixed

- A string-typed option no longer emits as a Lua boolean. The emitter inferred each value's type from its shape, and the Hyprlang boolean words include `no`, `on` and `off` — so `input:kb_layout = no`, the Norwegian layout, became `kb_layout = false` and Hyprland rejected it with `string type requires a string`. Option assignments now take their type from the schema, on every path that emits one: `keyword_to_lua`, the document walker, and the Hyprlang-to-Lua conversion. A `device { … }` block's fields resolve as the `input:` option they override. https://github.com/BlueManCZ/hyprmod/issues/96
  - `save()` re-serializes the whole Lua document, so this also rewrote values no caller had touched: an existing `kb_layout = "no"` became `false` after an edit to any unrelated key.
  - A value reaching a string option through a `$variable` is still typed from its shape; the declaration carries no type of its own.

### Changed

- `hyprland-schema` is now a runtime dependency, for those option types. Pin it to match the compositor when targeting an older Hyprland, since option types change between releases.

## [0.9.18] - 2026-09-30

### Fixed

- `parse_bind_line()` now separates the description field in `bindd` variants from the dispatcher and preserves it when serializing `BindData`. It previously parsed a described Lua keybind such as `bindd = SUPER, B, Browser, exec, firefox` as dispatcher `Browser`; editors consuming that model could replace the real command with an empty `exec` action. https://github.com/BlueManCZ/hyprmod/issues/88

## [0.9.17] - 2026-09-25

### Fixed

- A Lua config that prints no longer fails to load. The wrapper serialised its records to stdout, the same stream the config writes to, so one `print` (or a line from a command the config starts at load time) landed between two records and failed the JSON parse for the whole file, taking down every consumer that reads the config at startup. Records now go to a file the Python side names, and the wrapper's stdout is discarded. https://github.com/BlueManCZ/hyprmod/issues/87
- A config that calls `os.exit()` is reported instead of read as empty. No records reach the reader in that case, and the resulting empty `Document` looked like a config with nothing in it, which the next `save()` would have made true.

## [0.9.16] - 2026-08-27

### Fixed

- `fullscreen`, `cyclenext` and `swapnext` keep the mode their Hyprlang arg selects. All three translated to their bare Lua call, so `bind = SUPER, F, fullscreen, 1` emitted `hl.dsp.window.fullscreen()` and the bind toggled full screen instead of maximizing. They now emit `mode`/`action`, `next`/`tiled`/`floating` and `next`/`prev` respectively, and the reverse reader maps each back to its Hyprlang arg. https://github.com/BlueManCZ/hyprmod/issues/86
  - `fullscreen, 2` still emits the plain call: Hyprland has read every mode but `1` as full screen since the fullscreen-state refactor, and the Lua binding rejects a literal `"2"`.
  - `swapnext, prev` emits `{ prev = true }`, not `{ next = false }` — the Lua binding looks for a truthy `next` or `prev` and errors on a table with neither.
  - `cyclenext`'s `visible` and `hist` modes are dropped, matching what Hyprland's own legacy translator does with them.

## [0.9.15] - 2026-08-27

### Fixed

- A single-line rule with more than one effect no longer loses every effect after the first. `windowrule = match:class ^(kitty)$, float on, opacity 0.8, size 800 600` emitted `hl.window_rule({ match = …, float = true })` and dropped the rest without a word, on both the live-apply path (`keyword_to_lua`) and the document path for rules that hadn't been through `normalize_rules`. `layerrule` had the same hole. https://github.com/BlueManCZ/hyprmod/issues/79
- A rule body with no effect (`windowrule = match:class ^(kitty)$`) no longer emits `-- malformed windowrule: …`. A Lua comment evaluates cleanly, so a caller pushing it through `hyprctl eval` was told the rule applied when the compositor never received one. The emitters now return `None`, which `keyword_to_lua` raises as `ValueError` and the document walker lists in the manual-conversion block, matching how every other untranslatable line is handled.

### Changed

- The single-line rule emitters now build a `Rule` and hand it to `render_rule_lua`, the same renderer the document walker uses, instead of parsing the body a second way. The two paths had drifted (multi-effect support being the visible symptom), and a rule pushed live is now guaranteed to read identically to the one written to the config. `split_rule_body` moved to the shared core module so the normalisation pass and the emitters tokenise a body the same way.

## [0.9.14] - 2026-07-30

### Added

- `Document.lua` records whether a document was read from a Lua config, so consumers can tell the two formats apart without guessing from the file suffix.

### Fixed

- `Document.save()` writes Lua for documents read from a Lua config. It only ever emitted Hyprlang, so saving `hyprland.lua` (directly or through `hyprland-state`) replaced it with `.conf` syntax that Hyprland refuses to parse. A target path naming a format still wins, so saving a Lua document to `.conf` (or the reverse) converts it. https://github.com/BlueManCZ/hyprland-state/issues/2
- Editing an option read from a Lua config keeps its category prefix. Those assignments held the bare leaf in `key` while sitting at top level with no enclosing section, so the first `set()` rewrote `general:border_size = 2` as `border_size = 2`, losing the category on the Hyprlang path and in `migrate()`. https://github.com/BlueManCZ/hyprland-state/issues/2

## [0.9.13] - 2026-07-27

### Added

- Lua emitters for ten dispatchers that had none: `movewindoworgroup`, `movegroupwindow`, `execr`, `focusworkspaceoncurrentmonitor`, `focusurgentorlast`, `pass`, `swapactiveworkspaces`, `lockgroups`, `lockactivegroup` and `denywindowfromgroup`. In Lua mode a bind using any of them failed with "No Lua mapping for keyword", naming the bind keyword rather than the dispatcher that could not be translated. The reverse reader maps all ten back to their Hyprlang spelling. https://github.com/BlueManCZ/hyprmod/issues/70
- `lockgroups`, `lockactivegroup` and `denywindowfromgroup` translate their enable/disable words explicitly in both directions. Hyprlang reads an unrecognised value as disable while Lua's `parseToggleStr` falls back to toggle, and the accepted spellings differ per dispatcher (an empty arg enables `lockgroups` but disables `lockactivegroup`).

### Changed

- A bind that cannot be translated now names the dispatcher and its argument instead of the bind keyword: `No Lua mapping for dispatcher 'resizeactive' with arg 'l' in binde = '…'` rather than `No Lua mapping for keyword 'binde' = '…'`. The keyword was almost never the cause. Lines that aren't binds, and bind lines too malformed to parse, still report the keyword.

### Fixed

- `group_aware` and `on_current_monitor` are no longer dropped when reading Lua. Both hang off a call the reader already recognised, so a hand-written `hl.dsp.window.move({ direction, group_aware })` silently downgraded to `movewindow` and `hl.dsp.focus({ workspace, on_current_monitor })` to `workspace`.

## [0.9.12] - 2026-07-06

### Added

- `normalize_rules` is now exported from the package root. It collapses `windowrule` / `layerrule` lines into structured `Rule` nodes without rewriting deprecated keys — the consent-free subset of `migrate()` for callers that normalize on every write. https://github.com/BlueManCZ/hyprmod/pull/60

## [0.9.11] - 2026-07-05

### Fixed

- Plugin settings under `hl.plugin` (e.g. `hl.plugin.hyprbars.bar_height = 20`) no longer crash the Lua reader. Unknown plugin namespaces resolve to a no-op sink, so the rest of the config still loads; `hl.plugin.load` keeps recording. https://github.com/BlueManCZ/hyprland-config/pull/2
- A `require()` of a module that isn't installed no longer aborts the read — the error is recorded and parsing continues past it. Previously everything after the failing `require` was silently dropped. https://github.com/BlueManCZ/hyprland-config/pull/2

## [0.9.10] - 2026-06-29

### Fixed

- Workspace `layoutopt` rules now migrate to a nested `layout_opts` table (`layoutopt:direction:right` becomes `layout_opts = { direction = "right" }`) instead of a flat `layoutopt = "direction:right"` string that `hl.workspace_rule` rejects. Multiple `layoutopt:` entries collect into one table and fan back out on the reverse path. https://github.com/BlueManCZ/hyprmod/issues/53
- A variable whose value is a modifier combo (`$shiftMod = $mainMod SHIFT`) now re-joins with ` + ` in its Lua definition (`var_mainMod .. " + SHIFT"`). Previously the space-separated form leaked through, so a bind using `$shiftMod` expanded to the blob `SUPER SHIFT` that `hl.bind` reads as a single unknown keysym. Nested modifier variables resolve recursively; non-modifier multi-word variables (commands, paths) keep their spaces. https://github.com/BlueManCZ/hyprmod/issues/52

## [0.9.9] - 2026-06-21

### Added

- `global` bind dispatcher → `hl.dsp.global("APP:SHORTCUT")` for app-registered global shortcuts (hyprland-global-shortcuts-v1). Previously a bind like `bind = SUPER, period, global, caelestia:emoji` had no Lua mapping and failed to apply in Lua-mode configs. https://github.com/BlueManCZ/hyprmod/issues/49

## [0.9.8] - 2026-06-12

### Fixed

- Workspace rule selectors now always emit as Lua strings (`workspace = "1"` instead of `workspace = 1`). `hl.workspace_rule` declares the `workspace` field as a string; the integer form only worked through Lua's implicit number-to-string coercion and was flagged by lua-language-server. https://github.com/BlueManCZ/hyprmod/issues/48

## [0.9.7] - 2026-06-08

### Fixed

- A full `monitor = …` line now emits an explicit `disabled = false` in its `hl.monitor({…})` form. The Lua API is additive, so a previously-disabled output stayed dark on live re-enable (it only came back on a full config reload); legacy Hyprlang re-enables implicitly on a full line. https://github.com/BlueManCZ/hyprland-state/pull/1

## [0.9.6] - 2026-06-03

### Added

- Nested `match { … }` sub-blocks in block-form `windowrule` / `layerrule` now nest their matchers under the rule's `match` table instead of leaking into `hl.config` (which Hyprland rejected)

### Fixed

- Concatenated and mixed-case bind modifiers (`SUPERSHIFT`, `Alt`, `SUPER_SHIFT`) now decompose into canonical Lua tokens (`SUPER + SHIFT`); `hl.bind` read the verbatim form as an unknown keysym
- `hyprctl dispatch` embedded in a larger shell command (e.g. `… || hyprctl dispatch exit`) is now left verbatim instead of rewritten to Lua syntax `hyprctl` can't parse, which silently broke the keybind. https://github.com/BlueManCZ/hyprmod/issues/45

## [0.9.5] - 2026-05-27

### Added

- `togglesplit`, `swapsplit`, and `splitratio` dispatcher → `layoutmsg` migration and deprecation warnings for Hyprland 0.55

## [0.9.4] - 2026-05-27

### Fixed

- `noborder` and `norounding` v2→v3 windowrule migration now emits `border_size 0` / `rounding 0` instead of `no_border on` / `no_rounding on`, matching Hyprland 0.53+'s replacement effects
- v2 windowrule matcher splitting now preserves spaces inside regex values (e.g. `title:(^Settings — Albert$)`)

## [0.9.3] - 2026-05-26

### Fixed

- A single-color border with a redundant `0deg` (e.g. `general:col.active_border = 0xffed333b 0deg`) now emits the bare color `"0xffed333b"` rather than the `"<color> 0deg"` string, which Hyprland's Lua config manager rejects with `invalid color`. Multi-stop gradients and non-zero angles still emit the structured `{colors=…, angle=…}` table. https://github.com/BlueManCZ/hyprmod/issues/43

## [0.9.2] - 2026-05-21

### Fixed

- `serialize_lua_tree` now resolves cross-file `$variable` references. A `$terminal` defined in `variables.conf` and used in `keybindings.conf` previously leaked through as the literal `"$terminal"` (which Hyprland's Lua parser rejects). Such variables now emit as a bare `var_X = …` global in their defining file and read as that global elsewhere; file-local variables still emit as `local`, and single-chunk `serialize_lua` is unchanged
- `$var` references inside v3 `windowrule` / `layerrule` matchers and effects (e.g. `match:class $myclass`, `bordersize $mywidth`) now emit as the Lua `var_NAME` identifier instead of the literal `"$NAME"` string; the Rule emission path previously bypassed the variable-expansion step that the keyword path already used
- `hl.monitor` now always emits an `output` field, so the catch-all rule `monitor = , preferred, auto, 1` (empty output name) becomes `output = ""` instead of dropping the key — Hyprland's Lua API requires `output` to be a string. https://github.com/BlueManCZ/hyprland-config/pull/1

## [0.9.1] - 2026-05-21

### Changed

- `serialize_lua_tree` now bridges sourced sub-files with `require("module.name")` rather than an absolute `dofile(...)`. `require` is the form the shipped Hyprland example recommends and the only one the compositor's autoreload watches, so edits to a sub-file now trigger a reload. Sub-files `require` can't name — those outside the config directory, or with a literal `.` in the path — keep an absolute `dofile`
- `.conf.d` drop-in directories now flatten to a plain `X/` (`hyprland.conf.d/` becomes `hyprland/`) instead of the previous dotted `X.lua.d/`. The dot-free name still dodges a live `source = …/X.conf.d/*` glob in the untouched `.conf` and lets the drop-ins be named by `require`, so they reload on save like every other sub-file

### Fixed

- The Lua reader resolves `require()` against the main config file's directory (matching Hyprland's `package.path`) instead of the requiring file's directory, so a `require` in a nested sub-file finds the same file the compositor would; previously deeper sub-files were dropped from the parsed `Document`
- `LuaFile.unmapped` and the `-- TODO` manual-conversion block leaked the internal `\x01`/`\x02` variable-marker sentinels from `expand_value_lua` around any `$variable` in an untranslatable line, instead of the line's original text; both now record the source as written, e.g. `bind = $mainMod SHIFT, V, workspaceopt, allfloat`

## [0.9.0] - 2026-05-21

### Added

- `render_rule_hyprlang(rule, version=...)` and `serialize_hyprlang(doc, version=...)` accept the running Hyprland version and emit the grammar that compositor understands — v3 `windowrule = match:…` for 0.53+ (0.54+ for layerrules) and the older effect-first form (`windowrulev2 = effect, class:regex` / `layerrule = effect, namespace`) below those boundaries. `version=None` (the default) keeps emitting v3
- `render_rule_live(rule, version=...)` returns the `(keyword, value)` pairs to push via `hyprctl keyword` for live-apply — a single pair for v3, one per effect on the pre-v3 grammar (which is one-effect-per-line)
- Public `WINDOWRULE_V3_VERSION` / `LAYERRULE_V3_VERSION` constants and the canonical v2↔v3 rename maps (`V2_TO_V3_EFFECT`, `V2_TO_V3_MATCHER`, `V3_TO_V2_EFFECT`, `V3_TO_V2_MATCHER`, `V3_TO_LEGACY_LAYER_EFFECT`); the v2→v3 migration shares them so the round-trip stays consistent
- `parse_hyprlang_bool(value)` in `hyprland_config` — the single source of truth for translating Hyprlang's boolean vocabulary (`true`/`yes`/`on`/`1` and their negatives) into Python bools. Returns `None` when the value isn't bool-shaped, so callers pick the fallback explicitly
- `HYPRLAND_CONFIG_LUA` environment variable overrides the Lua interpreter the reader probes for; the default search now covers `lua5.5` and `lua5.2` alongside the existing `lua` / `lua5.4` / `lua5.3`

### Changed

- **Breaking:** dropped the deprecated `emit_migration_markers` parameter from `serialize_lua`, `serialize_lua_tree`, and `serialize_any`. It was a no-op since 0.6.6 — call sites should remove the kwarg
- **Breaking:** trimmed the top-level `hyprland_config` re-exports to the API actually consumed downstream. Internal AST nodes (`KeyValueLine`, `Line`, `Variable`, `Conditional`, `ErrorLine`, `SectionOpen`, `SectionClose`), value types (`Vec2`, `Gradient`), and helpers (`evaluate_expression`, `ExprError`, `is_keyword`, `BIND_FLAG_MAP`, `parse_file`) are now reachable only via their owning submodules

### Fixed

- Hyprlang serializer now uses `LAYER_BOOL_EFFECTS` (not `V3_BOOL_EFFECTS`) when auto-filling `on` for bare layer effects; `blur`/`xray`/`dim_around`/… no longer render without their required value
- `Color.parse` rejects strings with trailing garbage instead of silently swallowing them (the regex was anchored with `match` rather than `fullmatch`)
- `evaluate_expression("(1 + 2")` raises `ExprError("mismatched parentheses")` via a structural paren-count check instead of relying on CPython's English error wording
- `is_bind_keyword("bindeeeee")` now returns `False`; the matcher accepts each suffix flag char at most once

## [0.8.0] - 2026-05-20

### Fixed

- Hyprlang `$var` references in assignments, binds, and rules now survive Lua migration as named `local var_NAME` declarations instead of being inlined or surfacing as the literal string `"$var"` (which Hyprland rejected at reload — noctalia-colors). https://github.com/BlueManCZ/hyprmod/issues/38
- Block-form `windowrule { enable = 0; … }` emits Lua `enabled = false` instead of `enable = 0`

## [0.7.0] - 2026-05-20

### Added

- `Rule` line node for `windowrule` / `layerrule` entries. Both authored shapes — single-line `windowrule = match:K V, EFFECT ARGS` and block-form `windowrule { name = …; match:K = V; … }` — canonicalise into one structured node with `kind`, `name`, `enabled`, `matchers`, and `effects` fields after `migrate()` runs. `load_lua()` builds `Rule` nodes directly from `hl.window_rule(...)` / `hl.layer_rule(...)` tables, so consumers iterate structured fields instead of re-parsing stringly-typed bodies
- `render_rule_hyprlang()` / `render_rule_lua()` to render a single `Rule` to either output format. Hyprlang picks block-form vs. single-line based on whether `name` / `enabled` / multi-effect demand it; Lua always emits one `hl.window_rule({...})` / `hl.layer_rule({...})` call

### Fixed

- `hl.window_rule({ name = "X", … })` (Lua) no longer mis-renders the `name` field as a rule effect — named rules round-trip through `load_lua()` → `serialize_lua()` intact. https://github.com/BlueManCZ/hyprmod/issues/37
- Block-form `windowrule { match:class = … }` now parses with the correct full key (`windowrule:match:class`); previously the section prefix was silently dropped for keys containing a colon, breaking downstream lookups and round-tripping

## [0.6.6] - 2026-05-18

### Fixed

- Lua emitter no longer collapses `exec` and `exec-once` into the same `hl.on("hyprland.start", …)` block. `exec` now emits at top level (re-runs on reload, matching Hyprlang's semantics); `exec-once` stays inside `hl.on` so its callback fires only at session startup
- Lua reader maps `hl.exec_cmd(...)` calls inside `hl.on("hyprland.start", …)` back to `exec-once` rather than `exec`, preserving the distinction across round-trips
- Hyprlang boolean aliases `yes`/`no`/`on`/`off` (case-insensitive) now coerce to Lua `true`/`false` instead of quoted strings — Hyprland's Lua loader rejected the quoted form with `boolean type requires a bool`. Match is lenient on trailing characters, matching Hyprland's own parser

### Changed

- `emit_migration_markers` on `serialize_lua()`, `serialize_lua_tree()`, and `serialize_any()` is now a no-op. The `-- TODO: was exec-once` hint it controlled is unnecessary now that `exec` and `exec-once` are shape-distinct. Parameter kept for backwards compatibility

## [0.6.5] - 2026-05-18

### Added

- `# hyprlang if/elif/else/endif` blocks translate to Lua `if/elseif/else/end`; referenced `$VAR`s emit as `local` declarations. Supports `==`, `!=`, `>`, `<`, `>=`, `<=`, and bare-`$VAR` truthy checks. Compound expressions and `# hyprlang noerror` fall back to the manual-conversion block.
- `submap = NAME` … `submap = reset` blocks translate to `hl.define_submap(NAME, function() <hl.bind…> end)`; binds inside the range are scoped to the named submap instead of leaking to the global keymap.

### Fixed

- `# hyprlang if/endif` body lines no longer emit unconditionally in Lua output — previously the directives were dropped while their wrapped assignments leaked into the result.
- `$name = value # comment` variable definitions no longer keep the trailing `# comment` as part of the value, fixing every downstream `$name` expansion.
- `workspace = N` inside a `windowrule { … }` block stays as a field of the surrounding `hl.window_rule({...})` call instead of leaking out as a separate `hl.workspace_rule(...)`.
- `source = $HOME/...` (and other unresolved `$NAME` references) now expand from the environment when no config-scope variable shadows them, matching how Hyprland resolves source paths.
- `bind = SUPER, J, layoutmsg, togglesplit,` (trailing comma) no longer glues the empty trailing field onto the dispatcher arg as `"togglesplit,"`.

## [0.6.4] - 2026-05-17

### Added

- `dpms` dispatcher support in Lua emitter
- `hyprctl dispatch` translation for Lua mode (Hyprland 0.55+): whole-command `hyprctl dispatch VERB ARGS` collapses to native `hl.dsp.*` dispatchers; when embedded in shell scripts (e.g. `sleep 1 && hyprctl dispatch …`), the inner dispatch is rewritten in place to preserve timing semantics

## [0.6.3] - 2026-05-17

### Added

- `hyprland_version` parameter to `check_deprecated` skips rules whose `version_deprecated` is newer than the running Hyprland, so callers only see deprecations that have actually taken effect. Pair with `migrate(..., to_version=hyprland_version)` for the same gate on the rewrite side.

### Fixed

- `movewindowpixel` / `resizewindowpixel` / `resizeactive` translation between Hyprlang and Lua: previously emitted a non-existent `exact = true` field and silently flipped the relative/absolute default. Both directions now use the `relative` boolean correctly, and the Lua reader translates `hl.dsp.window.move({x, y})` back to `movewindowpixel` instead of an invalid `window.move` literal.

## [0.6.2] - 2026-05-17

### Fixed

- Workspace rule field translation between Hyprlang and Lua: field name renames (`gapsin` ↔ `gaps_in`, `bordersize` ↔ `border_size`, `defaultName` ↔ `default_name`, `on-created-empty` ↔ `on_created_empty`), inverted boolean sense for `border`/`rounding`/`shadow` (Hyprlang `border:false` ↔ Lua `no_border = true`), and CSS-shorthand gap expansion (`gapsout:5 10` ↔ `{top=5, right=10, bottom=5, left=10}`). Unknown fields pass through unchanged.
- `check_deprecated` no longer flags Hyprland 0.53+ v3 `windowrule` lines (those with a `match:` token) as deprecated v1

### Removed

- `input:numlock_by_default` → `input:kb_numlock` rename migration and its `check_deprecated` warning https://github.com/BlueManCZ/hyprmod/issues/34

## [0.6.1] - 2026-05-16

### Added

- `emit_migration_markers` parameter to `serialize_lua()`, `serialize_lua_tree()`, and `serialize_any()` to control whether `exec-once` migration hints appear in Lua output; tools doing repeat round-trip serialization of managed configs can pass `False` to suppress hints for non-interactive saves

## [0.6.0] - 2026-05-16

### Added

- Comment-grouped Lua output: `# Section header` lines in the Hyprlang source now emit as `-- Section header` in the Lua output and split following assignments into their own `hl.config({...})` call, preserving the topical structure the user wrote
- Public exports for the animation grammar: `ANIMATION_TREE`, `ANIM_FLAT`, `ANIM_LOOKUP`, `ANIM_CHILDREN`, `HYPRLAND_NATIVE_CURVES`, `AnimationData`, `BezierData`, and `get_styles_for()`
- Public exports for v3 rule grammar: `V3_BOOL_EFFECTS`, `V3_BOOL_MATCHERS`, `LAYER_BOOL_EFFECTS`
- Public `split_top_level()` helper — bracket-aware comma splitter used for window-rule / layer-rule bodies

### Changed

- `serialize_lua()` / `serialize_lua_tree()` no longer prepend a `-- Generated by hyprland-config …` banner, and the one-shot converter no longer adds one either; empty documents now serialize to an empty string (API breaking change)

## [0.5.0] - 2026-05-14

### Added

- Lua support: `serialize_lua()` emits Lua configs, `load_lua()` reads Lua configs back into `Document`, and `load_any()` / `serialize_any()` auto-select format by file suffix
- Lua output covers bind variants, rules (`windowrule`/`windowrulev2`/`layerrule`), `workspace`, `gesture`, `permission`, `device`, `exec` family, `unbind`, and plugin loading
- `serialize_lua_tree()` emits one `.lua` file per sourced document and wires parents via `dofile(...)`, including `.conf.d` -> `.lua.d` remapping
- Hyprlang -> Lua converter: `analyze_conversion()` produces a dry-run `ConversionPlan` (with `UnmappedLine` reports); `execute_conversion()` commits it as an all-or-nothing batch via staged writes and returns a `ConversionResult`
- `serialize_hyprlang()` reconstructs a `Document`'s Hyprlang text from its line nodes (explicit replacement for `Document.serialize()`)
- `load_lua()` requires a system `lua` interpreter on `PATH`; raises `LuaReaderError` (subclass of `ParseError`) when missing or when the user's Lua config fails to execute
- New public helpers: `keyword_to_lua()`, `emit_keyword_line()`, `emit_option_assignment()`, `dispatch_to_lua()`, `define_submap_to_lua()`, `normalize_gradient_string()`, `default_config_dir()`, `default_hyprlang_entrypoint()`, `default_lua_entrypoint()`, `default_entrypoint()`, and `parse_version()`
- New public types: `LuaFile` (per-file output of `serialize_lua_tree`), `ConversionPlan`, `ConversionResult`, `UnmappedLine`, `LuaReaderError`
- New migration coverage for Hyprland v0.55 (`dwindle:pseudotile`, `misc:vfr`, `render:cm_fs_passthrough`, `decoration:shadow:ignore_window`)

### Removed

- `Document.serialize()` method removed (API breaking change); use module-level `serialize_hyprlang(doc)` instead

### Fixed

- Sectioned key moves in migrations now reinsert keys into the correct target section instead of only rewriting `full_key`
- IPC-style bare-hex gradients (`AARRGGBB ... Ndeg`) can now be normalized to config-safe `0x` tokens

## [0.4.5] - 2026-05-01

### Fixed

- `bindm` lines rejected by Hyprland with `bind: too many args` - `BindData.to_line()` no longer appends a trailing comma when `arg` is empty; `bindm` is strict about argument count where other bind variants tolerate either form. https://github.com/BlueManCZ/hyprmod/issues/20
- `parse_bind_line` rejects non-bind lines - keywords other than `bind` / `binde` / `bindm` / ... now return `None` instead of a bogus `BindData`
- Empty `XDG_CONFIG_HOME` is now treated the same as unset; previously it resolved against the current working directory

### Changed

- Booleans now serialize as `true` / `false` (canonical Hyprlang form), replacing IPC-style `0` / `1`
- `Document.iter_lines()`, `target_documents()`, and `mark_dirty()` are now public APIs
- `value_to_conf` is now a thin `str()` pass-through; gradient hex auto-`0x`-prefixing moved to `Gradient.parse()`

## [0.4.4] - 2026-04-29

### Added

- `windowrulev2` -> `windowrule` v3 migration for Hyprland 0.52 -> 0.53: keyword rename, `key:value` matchers rewritten to `match:KEY VALUE`, boolean effects now include required `on`, snake_case effect/matcher renames (`noblur` -> `no_blur`, `initialClass` -> `initial_class`, ...), and `~key:value` negation rewritten to `match:key negative:value`

### Fixed

- v3 `windowrule` lines are no longer downgraded to v2; v3 lines are now detected by the presence of a `match:` token and skipped by v1 -> v2 migration
- Recovery for configs corrupted by `hyprland-config<0.4.4`: malformed lines shaped as `windowrulev2 = match:..., title:<v3 effect> ...` are now recognized and cleaned up to valid v3 form

## [0.4.3] - 2026-04-20

### Fixed

- Flat-syntax preservation in migrations: renaming a deprecated option on a flat colon-prefixed line (for example `decoration:blur_size = 8`) no longer drops the section prefix and rewrites it as `size = 8`

### Changed

- Expression evaluator rewritten on top of `ast`; behavior preserved while replacing the handwritten tokenizer/parser in `_expr.py`
- Unified key matching in `_model.py`: `_match_key()` now takes a comparator, so glob and equality paths share one implementation

### Chore

- Dev dependencies refreshed: `hypothesis` 6.151.9 -> 6.152.1, `pytest` 9.0.2 -> 9.0.3, `ruff` 0.15.7 -> 0.15.11

## [0.4.2] - 2026-04-05

### Fixed

- Hyphenated variable names are now parsed correctly (for example `$terminal-float = kitty`). https://github.com/BlueManCZ/hyprmod/issues/9

## [0.4.1] - 2026-04-02

### Fixed

- Colon-namespaced section parsing: section names containing colons (for example `plugin:dynamic-cursors { }`) are now parsed correctly; previously parser failed to recognize them as valid section blocks. https://github.com/BlueManCZ/hyprmod/issues/8

## [0.4.0] - 2026-03-31

### Removed

- `ParseError.source` renamed to `ParseError.source_name` (API breaking change)
- `BindData.owned` field removed; it was always `True` and unused
- `Color.to_string()` removed; use `str(color)` or `color.to_rgba()`
- `Gradient.to_string()` and `Vec2.to_string()` removed; use `str(gradient)` and `str(vec2)`

### Fixed

- Hyphenated section names now parse correctly, including plugin sections like `split-monitor-workspaces { }` and one-line blocks like `split-monitor-workspaces { count = 2 }`. https://github.com/BlueManCZ/hyprmod/issues/2

### Changed

- Simplified migration internals: `_DeprecationRule` and `_Migration` no longer use `frozen=True` with `object.__setattr__()` workarounds; computed fields now set via normal `__post_init__` assignment
- Cleaner predicate naming in document model: internal `_kv_matches_key` wrapper removed, `_kv_predicate` renamed to `_key_predicate`
- Stricter gradient detection in `value_to_conf()`: bare `"deg"` substring check replaced with a `\b\d+deg\b` regex to avoid false positives on non-gradient strings

## [0.3.0] - 2026-03-26

### Added

- Keyword bare-key matching: `find("animation")` and `find_all("animation")` now match keywords inside sections (for example inside `animations { }`), matching Hyprland behavior; section-qualified lookups like `find("animations:animation")` still work. Assignments still require full section-qualified keys
- Source exclusion in `find_all()` via new `exclude_sources` parameter accepting a frozenset of resolved paths whose source documents should be skipped

### Changed

- Tighter type annotations in `_values.py`: `Any` return types replaced with `bool | int | float | str` on `coerce_config_value()` and `value_to_conf()`, and `"choice"` type is now handled as `int`
- Glob matching in `find_all()` now matches keywords by both bare key and full section-qualified key

## [0.2.0] - 2026-03-24

### Added

- `parse_bind_line()` parses `bind = MODS, KEY, dispatcher, arg` lines into structured `BindData` with combo normalization, round-trip serialization, and display formatting
- `coerce_config_value()` converts config strings to typed Python values (`bool`, `int`, `float`); `value_to_conf()` converts back and normalizes gradient hex tokens with `0x` prefixes
- Public `is_bind_keyword()` API to detect bind-variant keywords (`bind`, `binde`, `bindm`, ...)

### Changed

- Source exclusion in queries: `get()` and `find()` accept `exclude_sources` to skip specific source files during resolution
- `Color.parse()` now accepts bare `AARRGGBB` format (8-digit hex without `0x`) used by Hyprland IPC responses
- `Color`, `Gradient`, and `Vec2` dataclasses now use `slots=True` for lower memory usage

## [0.1.1] - 2026-03-24

### Fixed

- Packaging: sdist and wheel now include only package code; tests and other non-package files are excluded from published artifacts
- Type safety: replaced `type: ignore` suppression in `Document.find()` with a proper `cast`, and cleaned up variable unpacking in `Document.set_variable()`
- Migration: hoisted `_V2_PREFIXES` constant out of inner function in `_migrate_windowrule_v1_to_v2`

## [0.1.0] - 2026-03-21

Initial release - round-trip parser and editor for Hyprland configuration files.

### Added

- Round-trip editing that preserves comments, blank lines, and formatting
- `source = ...` following across multiple files with glob and `~` expansion, symlink support, and cycle detection
- Zero dependencies; pure Python (3.12+)
- Atomic writes (temp file + fsync + rename)
- Nested `category { }` blocks, `device[name] { }` keyed sections, inline syntax (`general:gaps_in = 5`), and one-line blocks
- `$variable` definitions and expansion
- Expression evaluation (`{{2 + 2}}`) with `\{{` escape support
- Conditional directives (`# hyprlang if/elif/else/endif`) and `# hyprlang noerror`
- Comments, inline comments, and `##` escape handling
- Special keywords including bind variants, monitor, animation, bezier, env, exec, workspace, and windowrule
- Lenient parsing mode where unparseable lines become error nodes instead of raising
- Deprecation checking and automatic migration covering Hyprland v0.33-v0.53+
- Dirty tracking so `save()` only writes files that changed
- `ParseError` with file name and line number on malformed input

[0.9.22]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.22
[0.9.21]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.21
[0.9.20]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.20
[0.9.19]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.19
[0.9.18]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.18
[0.9.17]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.17
[0.9.16]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.16
[0.9.15]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.15
[0.9.14]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.14
[0.9.13]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.13
[0.9.12]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.12
[0.9.11]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.11
[0.9.10]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.10
[0.9.9]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.9
[0.9.8]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.8
[0.9.7]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.7
[0.9.6]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.6
[0.9.5]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.5
[0.9.4]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.4
[0.9.3]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.3
[0.9.2]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.2
[0.9.1]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.1
[0.9.0]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.9.0
[0.8.0]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.8.0
[0.7.0]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.7.0
[0.6.6]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.6.6
[0.6.5]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.6.5
[0.6.4]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.6.4
[0.6.3]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.6.3
[0.6.2]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.6.2
[0.6.1]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.6.1
[0.6.0]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.6.0
[0.5.0]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.5.0
[0.4.5]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.4.5
[0.4.4]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.4.4
[0.4.3]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.4.3
[0.4.2]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.4.2
[0.4.1]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.4.1
[0.4.0]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.4.0
[0.3.0]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.3.0
[0.2.0]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.2.0
[0.1.1]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.1.1
[0.1.0]: https://github.com/BlueManCZ/hyprland-config/releases/tag/v0.1.0
