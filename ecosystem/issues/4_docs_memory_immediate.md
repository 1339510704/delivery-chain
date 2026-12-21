# [Question / Feature] Guidance for immediate recall after agent-memory add(), and search result structure

### Background

We use `jiuwen_memory` to store RSI deviation signals (long-term memory) and retrieve them
when computing confidence for delivery-date promises.

### Observed behaviour

In our probe we do:

1. `add()` a short note with tags
2. `search()` immediately with a natural-language query

With a query semantically close to the stored note, we got `search_hits = 2` and the stored
note appeared as the top sample. With a loosely related query, the note was not recalled
immediately.

We also noticed the returned object shape is not fully obvious from the README, so we had to
inspect it at runtime to write a stable adapter.

### Request

Could the docs clarify:

1. Whether newly added items are immediately indexed for hybrid (keyword + vector) search,
   or whether there is an eventual-consistency window?
2. The exact return structure of `search()` (hits field name, score field, metadata fields),
   so downstream adapters can be written without runtime inspection?
3. Recommended query formulation for short Chinese notes with tags?

### Additional context

This is not a blocker for us — our adapter works and the component is in the real SDK mode.
We are asking so that other developers do not have to discover the same behaviour by trial
and error. We can help improve the documentation if useful.
