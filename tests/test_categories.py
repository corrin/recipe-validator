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
        # misfiled in the first crawl
        ("asparagus-strata-with-sourdough", "casseroles"),
        ("thrice-baked-rye-cookies", "biscuits-cookies"),
        ("potato-taleggio-pizza", "breads"),
        ("squidgy-lemon-ginger-cake", "cakes"),
        ("cape-cod-soft-molasses-cookies", "biscuits-cookies"),
        ("classic-scalloped-potatoes", "vegetables"),
        ("sugar-dusted-vanilla-shortbread", "biscuits-cookies"),
        ("chili-crisp-cottage-cheese-flatbreads", "breads"),
        ("gluten-free-zucchini-brownies", "cakes"),
        ("robin-egg-cake", "cakes"),
        ("pressure-cooker-teriyaki-pork-roast", None),
        ("wild-rice-pecan-and-dried-cranberry-bread", "breads"),
        ("apricot-jam", "sauces-preserves"),
        ("choc-caramel-cornflake-slice", "slices-bars"),
        ("beef-chili", "stews-braises"),
        ("tres-leches-cupcakes", "cakes"),
        ("hot-toddy-fruitcake", "cakes"),
        ("gingerbread-biscuits", "biscuits-cookies"),
        ("crispy-risotto-cakes-with-greens", "rice-grains"),
        ("slow-cooked-jambalaya", "rice-grains"),
        ("veggie-wraps-with-goat-cheese", None),
        ("about-us", None),
    ],
)
def test_category_of(slug, category):
    assert category_of(f"https://www.example.com/recipes/{slug}/") == category
