import app as web
from building_atlas_mcp import render as renderer


def test_compact_screen_is_web_only():
    assert 'compact=False' in str(__import__('inspect').signature(renderer.render))
    assert 'compact=True' in __import__('inspect').getsource(web.create_app)
    css = (renderer.ASSETS / 'compact.css').read_text()
    assert '@media screen' in css and '#compact-toggle' in css
