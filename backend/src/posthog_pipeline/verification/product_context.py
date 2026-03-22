"""Product context rendering — shared across all detection modes."""


def render_product_context(product_description: str) -> str:
    """Build a product context string for injection into the user prompt."""
    return product_description.strip()
