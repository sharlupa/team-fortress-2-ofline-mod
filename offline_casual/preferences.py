"""Import TF2 client preferences once into the independent native mod."""
import json
import re
from pathlib import Path


def commands(text):
    """Split Source cfg commands, preserving quoted semicolons and comments."""
    result, words, token = [], [], []
    quoted = started = False
    index = 0
    while index < len(text):
        char = text[index]
        if char == '\0':
            raise ValueError('NUL in client preferences')
        # Source's CCommand parser treats backslashes literally, including the
        # backslash key binding: bind "\" "-right".
        if char == '"':
            quoted = not quoted
            started = True
        elif not quoted and text[index:index + 2] == '//':
            end = text.find('\n', index)
            index = len(text) if end < 0 else end
            continue
        elif not quoted and (char.isspace() or char == ';'):
            if started:
                words.append(''.join(token))
                token, started = [], False
            if char in '\n;' and words:
                result.append(words)
                words = []
        else:
            if char in '\r\n' and quoted:
                raise ValueError('Multiline string in client preferences')
            token.append(char)
            started = True
        index += 1
    if quoted:
        raise ValueError('Unterminated string in client preferences')
    if started:
        words.append(''.join(token))
    if words:
        result.append(words)
    return result


PREFERENCE = re.compile(r'(?:cl_|tf_|hud_|snd_|mat_|r_|m_|joy_|sixense_|voice_|ds_|replay_|pyro_)[a-z0-9_]+\Z')
SIMPLE = {'cfgver', 'sensitivity', 'volume', 'fov_desired', 'viewmodel_fov',
          'viewmodel_offset_override', 'fps_max', 'rate', 'name', 'con_enable',
          'engine_no_focus_sleep', 'muzzleflash_light', 'zoom_sensitivity_ratio'}
SIMPLE.update(('mp_decals', 'sb_dontshow_maxplayer_warning'))
ACTIONS = {'wait', 'echo', 'impulse', 'voicemenu', 'lastinv', 'invnext', 'invprev',
           'taunt', 'weapon_taunt', 'use_action_slot_item', 'inspect', 'cancelselect',
           'toggleconsole', 'toggle_duck', 'toggle_zoom', 'screenshot', 'jpeg',
           'save_replay', 'open_charinfo_direct', 'open_charinfo_backpack',
           'changeteam', 'changeclass', 'dropitem', 'disguiseteam', 'disguise',
           'build', 'destroy', 'showmapinfo', 'askconnect_accept', 'say', 'say_team',
           'messagemode', 'messagemode2', 'voice_menu_1', 'voice_menu_2', 'voice_menu_3',
           'autoteam', 'next_map_vote', 'player_ready_toggle', 'show_quest_log'}
BUTTON = re.compile(r'[+-](?:attack2?|attack3|jump|duck|forward|back|moveleft|moveright|left|right|speed|walk|reload|use|showscores|voicerecord|taunt|inspect|use_action_slot_item|helpme|quickswitch|context_action)\Z')
SECRET = re.compile(r'password|passwd|token|secret|auth', re.I)


def preference(name):
    return not SECRET.search(name) and (name in SIMPLE or bool(PREFERENCE.fullmatch(name)))


def filtered(source):
    parsed = commands(source)
    aliases = set()

    def collect(items, depth=0):
        if depth > 12:
            return
        for words in items:
            if words[0].lower() == 'alias' and len(words) in (2, 3):
                aliases.add(words[1].lower())
                if len(words) == 3:
                    collect(commands(words[2]), depth + 1)
    collect(parsed)

    def valid(words, depth=0, bound=False):
        if depth > 12:
            return False
        name, *args = words
        name = name.lower()
        if SECRET.search(name):
            return False
        if name == 'alias':
            return len(args) in (1, 2) and (len(args) == 1 or all(valid(v, depth + 1) for v in commands(args[1])))
        if name == 'bind':
            return len(args) == 2 and all(valid(v, depth + 1, True) for v in commands(args[1]))
        if name in ('unbind', 'unbindall'):
            return len(args) == (name == 'unbind')
        if name in ('toggle', 'incrementvar'):
            return bool(args) and preference(args[0])
        if name in aliases or BUTTON.fullmatch(name) or re.fullmatch(r'slot[0-9]+', name):
            return True
        if name in ACTIONS:
            return bound or name in ('wait', 'echo')
        # A binding is only run by the player's key press. Preserve custom
        # commands and aliases defined by autoexec/class scripts too.
        if bound:
            return True
        return len(args) == 1 and preference(name)

    accepted = [words for words in parsed if valid(words)]
    skipped = sorted({words[0] for words in parsed if not valid(words)})
    return accepted, skipped


def render(items):
    def quote(value):
        if any(c in value for c in '\r\n\0"'):
            raise ValueError('Unsupported Source cfg argument')
        return '"' + value + '"'
    return ''.join(words[0] + ''.join(' ' + quote(v) for v in words[1:]) + '\n' for words in items)


def import_preferences(client, mod):
    """Migrate old installations too; keep subsequent independent mod changes."""
    mod, client = Path(mod), Path(client)
    marker = mod/'.offline-casual-preferences.json'
    if marker.is_symlink():
        raise ValueError('Unexpected preference marker symlink')
    if marker.exists():
        return json.loads(marker.read_text())
    source = client/'tf/cfg'
    destination = mod/'cfg'
    if destination.is_symlink() or not destination.resolve().is_relative_to(mod.resolve()):
        raise ValueError('Client preference directory escapes the mod')
    destination.mkdir(parents=True, exist_ok=True)
    report = {'version': 1, 'files': {}}
    # Class scripts are separate so changing class keeps its original controls.
    names = ['config.cfg', 'autoexec.cfg', 'scout.cfg', 'soldier.cfg', 'pyro.cfg',
             'demoman.cfg', 'heavyweapons.cfg', 'engineer.cfg', 'medic.cfg', 'sniper.cfg', 'spy.cfg']
    planned = []
    for name in names:
        original, target = source/name, destination/name
        if not original.is_file():
            continue
        if original.stat().st_size > 1024 * 1024:
            raise ValueError(f'Client preferences are unexpectedly large: {original}')
        if target.is_symlink() or not target.resolve().is_relative_to(mod.resolve()):
            raise ValueError(f'Client preferences escape the mod: {target}')
        accepted, skipped = filtered(original.read_text(encoding='utf-8', errors='replace'))
        existing = target.read_text() if target.exists() else ''
        imported = '// Imported TF2 client preferences. Independent mod copy.\n' + render(accepted)
        # Preserve SDK-specific settings, then override with retail preferences.
        content = existing + '\n' + imported if name == 'config.cfg' else imported + '\n' + existing
        planned.append((target, existing, content))
        report['files'][name] = {'commands': len(accepted), 'skipped': skipped}
    for target, existing, content in planned:
        backup = target.with_name(target.name + '.before-tf2-import')
        temporary = target.with_name(target.name + '.importing')
        if temporary.is_symlink() or backup.is_symlink():
            raise ValueError(f'Unexpected preference import symlink: {target}')
        if target.exists() and not backup.exists():
            backup.write_text(existing)
        temporary.write_text(content)
        temporary.replace(target)
    marker.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')
    return report
