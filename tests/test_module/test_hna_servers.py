from types import SimpleNamespace

from module.hna import discovery, servers

CLIENT = r"D:\Games\Nexus Anima\games\NexusAnima Game\NexusAnima.exe"
FOLDER = r"d:\games\nexus anima\games\nexusanima game"


def config(**values):
    return SimpleNamespace(get_value=lambda key, default=None: values.get(key, default))


def test_detects_server_from_hoyoplay_records_then_config_ini():
    assert servers.detect(CLIENT, installed={FOLDER: "abc_global"}, read_lines=lambda _: None) is servers.GLOBAL
    lines = {r"D:\Games\Nexus Anima\games\NexusAnima Game\config.ini": ["[General]", "game_version=0.75.0", "cps=mihoyo"]}
    assert servers.detect(CLIENT, installed={}, read_lines=lines.get) is servers.CN
    hoyoverse = ["[General]", "cps=hoyoverse"]
    assert servers.detect(CLIENT, installed={}, read_lines=lambda _: hoyoverse) is servers.GLOBAL
    assert servers.detect(CLIENT, installed={}, read_lines=lambda _: ["[General]", "cps=unknown"]) is None
    assert servers.detect(r"D:\Other\Game.exe", installed={FOLDER: "abc_cn"}) is None


def test_setting_overrides_and_auto_falls_back_to_cn():
    assert servers.resolve(config(game_server="global"), detector=lambda _: servers.CN) is servers.GLOBAL
    assert servers.resolve(config(game_server="auto", game_path=CLIENT), detector=lambda _: servers.GLOBAL) is servers.GLOBAL
    assert servers.resolve(config(game_server="auto"), detector=lambda _: None) is servers.CN

    def broken(_):
        raise OSError("registry")
    assert servers.resolve(config(), detector=broken) is servers.CN


def test_ui_language_maps_to_hoyoplay_codes():
    assert [servers.content_language(code) for code in ("zh_CN", "zh_TW", "en_US", "ja_JP", "ko_KR", "fr_FR", None)] \
        == ["zh-cn", "zh-tw", "en-us", "ja-jp", "ko-kr", "zh-cn", "zh-cn"]


def test_discovery_reads_the_standalone_launcher_layout():
    base = r"Software\miHoYo\HYP\standalone\1_1\abc_cn"
    subkeys = {
        r"Software\miHoYo\HYP\standalone": ["1_1"],
        base: ["43JGi7muvL"],
    }
    strings = {base + r"\43JGi7muvL\abc_cn": r"D:\Games\Nexus Anima\games\NexusAnima Game"}

    def read_subkeys(hive, view, path):
        return subkeys.get(path, [])

    def read_string(hive, view, path, name):
        return strings.get(path) if name == "GameInstallPath" else None

    assert discovery.find_businesses(read_subkeys, read_string) == {FOLDER: "abc_cn"}
    assert discovery.find_installed(read_subkeys, read_string, lambda p: p.lower() == CLIENT.lower(),
                                    lambda _: None) == [CLIENT]
