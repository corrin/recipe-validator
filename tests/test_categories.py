import pytest

from recipe_validator.get.spider import category_of


@pytest.mark.parametrize(
    "slug, category",
    [
        ("classic-tuna-noodle-casserole", "casseroles"),
        ("french-onion-soup-recipe", "soups"),
        ("beef-bourguignon", "stews-braises"),
        ("butter-chicken-murgh-makhani-curry", "curries"),
        ("perfect-roast-chicken", "roasts"),
        ("chicken-pot-pie", "savoury-pies"),
        ("anzac-biscuits", "biscuits-cookies"),
        ("caramel-slice", "slices-bars"),
        ("lemon-drizzle-cake", "cakes"),
        ("banana-bread", "cakes"),
        ("basic-white-bread", "breads"),
        ("crab-cakes", "fish-seafood"),
        ("pancakes", None),
        ("about-us", None),
    ],
)
def test_category_of(slug, category):
    assert category_of(f"https://www.example.com/recipes/{slug}/") == category
