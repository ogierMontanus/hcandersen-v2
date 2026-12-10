"""Fast lookup of word comments for the ODD.

sv.odd finds each comment by searching the whole comment table of the file,
which takes over a quarter of an hour for the longest book. build.py replaces
that search, in its own copy of the ODD, with a call to tp:word_comment().
"""

from elementpath.xpath_nodes import XPathNode as _Node

_XML_ID = "{http://www.w3.org/XML/1998/namespace}id"
_last = (None, {})


def word_comment(word, target):
    """The table row that holds the comment on a word."""
    global _last
    tree = word.tree if isinstance(word, _Node) else None
    if tree is None or not target:
        return None
    if _last[0] is not tree:
        rows = {}
        for element, node in tree.elements.items():
            if isinstance(element.tag, str) and element.tag.endswith("}row") and element.get(_XML_ID):
                rows.setdefault(element.get(_XML_ID), node)
        _last = (tree, rows)
    key = target.value if isinstance(target, _Node) else target
    return _last[1].get(str(key))
