"""Desktop design tokens from the UI redesign palette and 4 px grid."""
from dataclasses import dataclass


BRAND_COLOR = '#3694d5'


@dataclass(frozen=True)
class Palette:
    brand: str
    deep: str
    sky_blue: str
    success: str
    warning: str
    error: str
    info: str
    chart_series: str


LIGHT = Palette(
    brand=BRAND_COLOR, deep='#2674b3', sky_blue='#64b5ec',
    success='#0f7b0f', warning='#9d5d00', error='#c42b1c', info='#005fb8',
    chart_series='#2f86c8',
)
DARK = Palette(
    brand='#6cc0eb', deep='#6cc0eb', sky_blue='#7cc3f2',
    success='#6ccb5f', warning='#fce100', error='#ff99a4', info='#99c9ff',
    chart_series='#5ab4e4',
)

GRID = 4
PAGE_MARGIN = 32
CARD_SPACING = 12
CARD_PADDING = 16
SETTING_ROW_MIN_HEIGHT = 52

CARD_RADIUS = 8
GREETING_RADIUS = 12
CONTROL_RADIUS = 5
PILL_RADIUS_MIN = 11
PILL_RADIUS_MAX = 16
DIALOG_RADIUS = 12
