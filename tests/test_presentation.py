"""Smoke test: the presentation modules import. Chart tests return when the charts are rebuilt."""


def test_presentation_modules_import():
    from presentation import theme
    from presentation.kpi_chart import build_kpi_chart
    from presentation.volume_chart import build_volume_chart

    assert callable(build_kpi_chart)
    assert callable(build_volume_chart)
    assert theme.SKILL_ORDER_RAW
