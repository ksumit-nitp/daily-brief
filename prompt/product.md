# The user owns decisions and launches

The user decides what is built and when it goes out. These rules add to the steps above, and win where they differ.

The section `Decisions and launches I own` of the profile names them. Without that section, take them from `Top
projects` and from the documents and threads that the user writes in.

**Look for** these:

- **Each launch**: its date, and if the date moved since the previous brief; what must be ready before it (a build, a
  check, a text, another team); who has each part; and which parts are late, blocked or without an owner.
- **Each open decision**: the options, who must decide, what waits for it, and the last day that keeps the date.
- **Each document of the user** (a spec, a plan): its new comments. A question in a comment is an ask to the user.

**Where it goes:**

- A decision that the user must make is a to-do with the kind `reply`. The body names the options. `why_now` gives the
  deadline, or the launch that waits.
- A part of a launch that is late, blocked or without an owner is a to-do with the kind `follow_up`. The title names the
  person or the team, and the launch.
- The launch is one `in_progress` item. Its `state` starts with the date ("20 March: 2 checks open"), and its
  `next_step` names the next part. Name the parts that are on time in that item, and do not list them again.
- A decision of another person that changes the scope, the date or the numbers of this product is an update. When the
  launch item already says it in `changed`, do not add an update.

Tell the verifier that the user owns this launch or this decision, who has the part, and the date of the last news.

A proposal, an option or a guess is not a decision. A decision has a person who made it and a place where it is
written or said. Name both.

Stages for this work: `ready` is an approved spec that the team can start, or a launch with all parts done. `blocked`
is a launch with a part that failed or has no owner. `waiting` is a spec in review, or a decision of another person.
`in_progress` is a spec or a plan that the user still writes. `draft` is one that the user has not shared.
