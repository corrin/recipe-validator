from recipe_validator.cook.thermal import (
    BACON,
    CHICKEN_THIGH,
    Layer,
    oven,
    pan,
    simulate,
)


def thigh(mm: float) -> list[Layer]:
    return [Layer(CHICKEN_THIGH, mm)]


def wrapped_thigh(mm: float, bacon_mm: float = 4) -> list[Layer]:
    return [Layer(BACON, bacon_mm), Layer(CHICKEN_THIGH, mm), Layer(BACON, bacon_mm)]


def test_boneless_thigh_in_hot_oven_is_in_real_world_range():
    # Typical recipes: boneless thighs, 200 °C, 18-25 min.
    result = simulate(thigh(25), oven(200))
    assert result.reached_target
    assert 15 <= result.minutes <= 28


def test_cook_time_scales_roughly_with_thickness_squared():
    thin = simulate(thigh(15), oven(200)).minutes
    thick = simulate(thigh(30), oven(200)).minutes
    # Pure conduction would be 4x; surface resistance pulls it lower.
    assert 2.5 <= thick / thin <= 4.5


def test_bacon_wrap_slows_cooking():
    bare = simulate(thigh(25), oven(200)).minutes
    wrapped = simulate(wrapped_thigh(25), oven(200)).minutes
    assert wrapped > bare * 1.3


def test_surface_stays_at_boiling_until_dry():
    result = simulate(thigh(25), oven(200), core_target_c=None, max_minutes=2)
    assert result.surface_dry_at_min == (None, None)
    assert all(t <= 100.0 + 1e-6 for t in result.surface_temp_c)
    assert result.browning_index == (0.0, 0.0)


def test_pan_browns_the_bottom_not_the_top():
    result = simulate(thigh(15), pan(220), core_target_c=None, max_minutes=10)
    bottom, top = result.browning_index
    assert bottom > 1.0
    assert top == 0.0
