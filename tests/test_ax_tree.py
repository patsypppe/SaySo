from dataclasses import dataclass

from sayso.actions.ax_tree import MAX_FOUND, find_elements, find_menu_item, menu_paths, screen_elements


@dataclass(frozen=True)
class Node:
    role: str = "AXGroup"
    title: str = ""
    value: object = None
    subrole: str = ""
    children: tuple["Node", ...] = ()
    frame: tuple[float, float, float, float] | None = None


def attribute(node: Node, name: str) -> object:
    return {
        "AXRole": node.role,
        "AXTitle": node.title,
        "AXValue": node.value,
        "AXSubrole": node.subrole,
        "AXChildren": node.children,
        "AXEnabled": True,
    }.get(name)


def never() -> bool:
    return False


def item(title: str, *children: Node) -> Node:
    sub = (Node("AXMenu", children=children),) if children else ()
    return Node("AXMenuItem", title, children=sub)


def bar(*menus: Node) -> Node:
    return Node("AXMenuBar", children=menus)


def menu(title: str, *items: Node) -> Node:
    return Node("AXMenuBarItem", title, children=(Node("AXMenu", children=items),))


SAVE = item("Save")
MENUS = bar(
    menu("Apple", item("Shut Down…")),
    menu("File", SAVE, item("Export", item("PDF…")), item("")),
)


def test_menu_paths_include_submenus_and_skip_the_apple_menu() -> None:
    assert menu_paths(MENUS, attribute, deadline=never) == [
        ("File", "Save"),
        ("File", "Export"),
        ("File", "Export", "PDF…"),
    ]


def test_find_menu_item() -> None:
    assert find_menu_item(MENUS, attribute, ("File", "Save")) is SAVE
    assert find_menu_item(MENUS, attribute, ("File", "Missing")) is None
    assert find_menu_item(MENUS, attribute, ("Apple", "Shut Down…")) is None


def test_menu_paths_stop_at_the_deadline() -> None:
    assert menu_paths(MENUS, attribute, deadline=lambda: True) == []


def test_screen_elements_keep_useful_ones_in_order_and_never_read_secrets() -> None:
    read: list[Node] = []
    secret = Node("AXTextField", "Password", "hunter2", "AXSecureTextField")

    def watched(node: Node, name: str) -> object:
        if name == "AXValue":
            read.append(node)
        return attribute(node, name)

    window = Node(
        "AXWindow",
        children=(
            Node("AXButton", "OK"),
            Node(children=(Node("AXTextArea", "Body", "x" * 500),)),
            Node("AXImage"),
            secret,
        ),
    )
    found = screen_elements(window, watched, deadline=never)
    assert [(e.role, e.label) for e in found] == [
        ("AXButton", "OK"),
        ("AXTextArea", "Body"),
        ("AXTextField", "Password"),
    ]
    assert len(found[1].value) <= 80 and found[2].value == ""
    assert secret not in read


def test_screen_elements_are_limited() -> None:
    window = Node("AXWindow", children=tuple(Node("AXButton", str(n)) for n in range(500)))
    assert len(screen_elements(window, attribute, deadline=never)) == 100


# --- scroll areas, for "scroll the sidebar" ---


def test_scroll_areas_keep_the_outermost_and_skip_tiny_ones() -> None:
    from sayso.actions.ax_tree import scroll_areas
    from sayso.models import Pane

    frames: dict[int, tuple[float, float, float, float]] = {}

    def area(x: float, y: float, w: float, h: float, *children: Node) -> Node:
        node = Node("AXScrollArea", children=children)
        frames[id(node)] = (x, y, w, h)
        return node

    inner = area(10, 10, 100, 100)
    window = Node("AXWindow", children=(area(0, 0, 200, 800, inner), area(200, 0, 800, 800), area(5, 5, 20, 20)))
    found = scroll_areas(window, attribute, lambda node: frames.get(id(node)), deadline=never)
    assert found == [Pane(0, 0, 200, 800), Pane(200, 0, 800, 800)]


def test_text_boxes_are_all_found_and_a_cut_short_search_finds_none() -> None:
    from sayso.actions.ax_search import find_text_boxes

    tree = {
        "window": {"AXRole": "AXWindow", "AXChildren": ["link", "box", "hidden"]},
        "link": {"AXRole": "AXLink"},
        "box": {"AXRole": "AXTextArea"},
        "hidden": {"AXRole": "AXTextField"},
    }

    def attribute(element: str, name: str) -> object:
        return tree[element].get(name)

    usable = lambda element: element != "hidden"  # noqa: E731
    assert find_text_boxes("window", attribute, usable=usable, deadline=lambda: False) == ["box"]
    assert find_text_boxes("window", attribute, usable=usable, deadline=lambda: True) is None


# --- what is on screen, and finding by words (any app, any page) ---

VIEW = (0.0, 0.0, 800.0, 600.0)


def frame_of(node: Node) -> tuple[float, float, float, float] | None:
    return node.frame


def link(title: str, y: float | None = None, *children: Node) -> Node:
    return Node("AXLink", title, frame=None if y is None else (10.0, y, 300.0, 20.0), children=children)


def test_only_what_is_on_screen_is_listed() -> None:
    page = Node("AXWebArea", children=(link("Top", 10), link("Below", 900), link("No frame")))
    found = screen_elements(page, attribute, deadline=never, frame_of=frame_of, view=VIEW)
    assert [e.label for e in found] == ["Top", "No frame"]


def test_after_a_scroll_the_next_part_is_listed() -> None:
    page = Node("AXWebArea", children=(link("Top", -500), link("Below", 100)))
    found = screen_elements(page, attribute, deadline=never, frame_of=frame_of, view=VIEW)
    assert [e.label for e in found] == ["Below"]


def test_a_long_page_does_not_hide_what_is_on_screen() -> None:
    above = tuple(link(f"old {n}", -1000.0 - n) for n in range(300))
    page = Node("AXWebArea", children=(*above, link("Yahoo Weather", 200)))
    found = screen_elements(page, attribute, deadline=never, frame_of=frame_of, view=VIEW)
    assert [e.label for e in found] == ["Yahoo Weather"]


def test_find_searches_the_whole_window_past_the_first_hundred() -> None:
    many = tuple(link(f"result {n}", 2000.0 + n) for n in range(400))
    page = Node("AXWebArea", children=(*many, link("Yahoo Weather · Bloomington", 9000)))
    [hit] = find_elements(page, attribute, "yahoo", deadline=never)
    assert hit.label == "Yahoo Weather · Bloomington" and hit.role == "AXLink"


def test_find_gives_the_link_around_matching_text() -> None:
    inner = Node("AXStaticText", value="Yahoo Weather")
    target = Node("AXLink", children=(Node("AXHeading", children=(inner,)),))
    [hit] = find_elements(Node("AXWebArea", children=(target,)), attribute, "Yahoo", deadline=never)
    assert hit.role == "AXLink" and hit.label == "Yahoo Weather" and hit.handle is target


def test_find_lists_a_link_once_however_many_texts_match() -> None:
    target = Node("AXLink", "Yahoo", children=(Node("AXStaticText", value="Yahoo Weather"),))
    assert len(find_elements(target, attribute, "yahoo weather", deadline=never)) == 1


def test_when_some_match_every_word_only_those_are_given() -> None:
    page = Node("AXWebArea", children=(link("Search"), link("Yahoo search results"), link("Yahoo")))
    found = find_elements(page, attribute, "yahoo search", deadline=never)
    assert [e.label for e in found] == ["Yahoo search results"]


def test_otherwise_the_most_words_come_first() -> None:
    page = Node("AXWebArea", children=(link("Search"), link("Yahoo Weather"), link("Home")))
    found = find_elements(page, attribute, "yahoo search result", deadline=never)
    assert [e.label for e in found] == ["Search", "Yahoo Weather"]


def test_words_match_whole_words_not_pieces_of_them() -> None:
    page = Node("AXWebArea", children=(link("Shopping"), link("Wind"), Node("AXButton", "Sign in")))
    assert [e.label for e in find_elements(page, attribute, "sign in", deadline=never)] == ["Sign in"]


def test_a_word_may_be_the_start_of_a_longer_one() -> None:
    page = Node("AXWebArea", children=(link("See all reviews"), link("Home")))
    assert [e.label for e in find_elements(page, attribute, "review", deadline=never)] == ["See all reviews"]


def test_file_names_match() -> None:
    rows = Node("AXOutline", children=(Node("AXRow", "router.py"), Node("AXRow", "routes.py")))
    assert [e.label for e in find_elements(rows, attribute, "router.py", deadline=never)] == ["router.py"]


def test_a_link_named_otherwise_shows_the_text_that_matched() -> None:
    target = Node("AXLink", "Bloomington Weather Forecast", children=(Node("AXStaticText", value="Yahoo Weather"),))
    [hit] = find_elements(target, attribute, "yahoo", deadline=never)
    assert hit.label == "Bloomington Weather Forecast (Yahoo Weather)"


def test_find_also_names_buttons_and_tabs_in_any_app() -> None:
    window = Node("AXWindow", children=(Node("AXButton", "Save changes"), Node("AXTab", "Reviews")))
    assert [e.label for e in find_elements(window, attribute, "reviews", deadline=never)] == ["Reviews"]


def test_find_with_no_match_finds_nothing() -> None:
    assert find_elements(Node("AXWebArea", children=(link("Home"),)), attribute, "yahoo", deadline=never) == []


def test_find_never_matches_a_password() -> None:
    secret = Node("AXTextField", value="yahoo123", subrole="AXSecureTextField")
    assert find_elements(Node("AXWindow", children=(secret,)), attribute, "yahoo", deadline=never) == []


def test_find_is_capped() -> None:
    page = Node("AXWebArea", children=tuple(link(f"yahoo {n}") for n in range(MAX_FOUND + 10)))
    assert len(find_elements(page, attribute, "yahoo", deadline=never)) == MAX_FOUND


def test_filler_words_do_not_match_on_their_own() -> None:
    page = Node("AXWebArea", children=(link("Opens in new tab"), link("Bloomington, IN Weather")))
    assert find_elements(page, attribute, "sign in", deadline=never) == []


def test_words_for_the_kind_of_thing_are_not_searched_for() -> None:
    page = Node("AXWebArea", children=(link("Yahoo Weather"), link("Search results"), link("Skip link")))
    found = find_elements(page, attribute, "the yahoo search result link", deadline=never)
    assert [e.label for e in found][0] == "Yahoo Weather"


def test_only_filler_words_are_still_searched() -> None:
    page = Node("AXWebArea", children=(link("Next"), Node("AXButton", "Link")))
    assert [e.label for e in find_elements(page, attribute, "link", deadline=never)] == ["Link"]


def test_a_rare_word_counts_for_more_than_a_common_one() -> None:
    page = Node("AXWebArea", children=(
        link("Search"), Node("AXButton", "Search by voice"), link("Search tools"), link("Yahoo Weather"),
    ))
    found = find_elements(page, attribute, "yahoo search", deadline=never)
    assert found[0].label == "Yahoo Weather"
