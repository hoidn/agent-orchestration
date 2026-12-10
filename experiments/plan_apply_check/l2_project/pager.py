"""Split a list of items into pages."""


def pages(items, per_page):
    """Return how many pages are needed to show `items` items, `per_page` to a page."""
    return items // per_page


def page(seq, number, per_page):
    """Return the items on page `number` (counted from 1)."""
    start = (number - 1) * per_page
    return seq[start:start + per_page]
