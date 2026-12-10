from pager import page, pages


def test_pages_exact():
    assert pages(10, 5) == 2


def test_pages_with_a_remainder():
    assert pages(11, 5) == 3


def test_pages_with_fewer_items_than_a_page():
    assert pages(1, 5) == 1


def test_pages_of_nothing():
    assert pages(0, 5) == 0


def test_last_page():
    assert page(list(range(11)), 3, 5) == [10]
