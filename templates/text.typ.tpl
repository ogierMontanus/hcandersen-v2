// The look of the PDF files. pdf.py puts the title page at the BODY line.
#set page(paper: "a5", margin: (x: 18mm, y: 20mm), numbering: "1")
#set text(font: "Libertinus Serif", size: 10.5pt, hyphenate: true)
#set par(justify: true, leading: 0.62em, spacing: 0.62em)
#show heading: set text(size: 10.5pt, weight: "regular", hyphenate: false)
#show heading: set block(above: 2em, below: 1.4em)
#show heading: set par(justify: false)
#show emph: it => text(style: "italic", it.body) // also within other italics
#show footnote.entry: set text(size: 8pt)
#show footnote.entry: set par(justify: false)
#show table: set par(justify: false)
#set table(stroke: none, align: left, inset: 0pt, column-gutter: 1em, row-gutter: 0.8em)

// Names used in the edition's @rend attributes
#let indent(width) = body => {
  // Not par(), which drops any block inside it, such as a speaker's name
  set par(first-line-indent: (amount: width, all: true))
  parbreak()
  body
  parbreak()
}
#let opm-css-fns = (
  noIndent: indent(0pt),
  firstIndent: indent(1.2em),
  secondIndent: indent(2.4em),
  thirdIndent: indent(3.6em),
  center: body => align(center, body),
  right: body => align(right, body),
  normal: body => text(style: "normal", body),
  raised: body => super(body),
  pb: body => none,
)
#let opm-xref(id, body) = context {
  let target = label(id)
  if query(target).len() > 0 { link(target, body) } else { body }
}
[% include "opm_css.typ" %]

[[ $context?odd_typst ]]

// Plays: each speech is a block, with the speaker's name on a line of its own
#let speech(body) = block(above: 1em, below: 1em, body)
#let speaker(body) = block(below: 0.62em, sticky: true, body)
#let (tei_sp1, tei_sp2, tei_speaker1, tei_speaker2) = (speech, speech, speaker, speaker)
#let tei_trailer1(body) = body

// The contents list of long works: the same chapters as on the website
#let contents(title, chapters) = {
  block(below: 1.4em, text(size: 1.3em, weight: "bold", title))
  let open = ""
  for (i, (part, name)) in chapters.enumerate() {
    if part != open and part != "" { block(above: 1em, below: 0.62em, sticky: true, part) }
    open = part
    let place = label("chapter-" + str(i))
    block(above: 0.62em, below: 0.62em, link(place, grid(
      columns: (1fr, auto), column-gutter: 4pt, align: (left, right + bottom),
      pad(left: if part == "" { 0pt } else { 1.2em }, {
        set par(justify: false)
        name
        box(width: 1fr, inset: (left: 4pt), repeat(gap: 2pt)[.])
      }),
      context counter(page).at(place).first(),
    )))
  }
  pagebreak()
}

// BODY
[[ $context?content_typst ]]
