# Architecture

Four diagrams of the apartment-search agent, as of 2026-12-12: two overviews first, then two detailed diagrams.

- **The two overviews** are written by hand, to be read in ten seconds. Unit tests check that they name every node of the real graph, which steps are the model and which are code, and the caps of the agent. No test checks how they are drawn.
- **Diagram 1, the agent flow,** is drawn from the real LangGraph graph of `agent.py` by `architecture_diagram.py`. A unit test fails when it no longer matches the graph.
- **Diagram 2, data, tools and guardrails,** is written by hand. No test checks it.

What is built today is stage e2: the fixed pipeline of e1 inside a small bounded loop, with a question to the renter and a relaxation step. It was built and tested with fake models only: no request was sent to a real model at stage e2. Everything marked **planned** is not in the code.

Overview 1 and the block of diagram 1 were rewritten on 2026-12-12 and were not looked at as drawn diagrams yet: only their text was checked, by the unit tests.

## Overview 1. The agent flow

One turn, from the renter's message to the cards, or to a question. Details below: [1. The agent flow](#1-the-agent-flow).

```mermaid
flowchart TD
	message(["Renter message"]):::io
	understand("understand<br/>1 model request"):::model
	check_criteria("check_criteria<br/>validates, no repair"):::code
	stop("stop with message<br/>place not in data"):::code
	search("search<br/>filters, rules, embeddings"):::code
	route("route<br/>go on, ask, or nothing found / too many"):::code
	ask_user("ask_user<br/>interrupt, the question is built in code"):::code
	relax_or_narrow("relax_or_narrow<br/>model: relax one feature, or ask"):::model
	explain("explain<br/>code reasons + one model sentence"):::model
	results_only("results only<br/>number check failed"):::code
	cards(["Cards to renter"]):::io
	question(["Question to renter"]):::io

	message --> understand --> check_criteria --> search --> route --> explain --> cards
	check_criteria --> stop
	route --> ask_user
	route --> relax_or_narrow
	relax_or_narrow --> search
	relax_or_narrow --> ask_user
	relax_or_narrow --> explain
	ask_user --> question
	question -->|"the answer is a new turn"| understand
	explain --> results_only

	subgraph legend["Legend"]
		legend_model("Model request"):::model
		legend_code("Code step"):::code
	end
	cards ~~~ legend_model
	cards ~~~ legend_code

	classDef model fill:#ffe0b2,stroke:#e65100,color:#1a1a1a
	classDef code fill:#e3f2fd,stroke:#1565c0,color:#1a1a1a
	classDef io fill:#f5f5f5,stroke:#9e9e9e,color:#1a1a1a
```

The overview shows steps, not graph nodes: in the code `check_criteria` runs inside the node `understand`. There is one `route`, after `search`, and it is plain code. `relax_or_narrow` sends a model request only when nothing was found and a feature can be relaxed; when too many listings were found, code adds a narrowing question to the cards.

## Overview 2. Data, tools and guardrails

What the agent reads and writes, the tools it calls, and the four guardrails. Details below: [2. Data, tools and guardrails](#2-data-tools-and-guardrails).

```mermaid
---
config:
  flowchart:
    rankSpacing: 25
    nodeSpacing: 25
---
flowchart TB
	subgraph system[" "]
		direction LR
		subgraph local_data["Local data"]
			direction TB
			listings["listings.json<br/>merged corpus"]:::io
			index["index (.npy)<br/>sentence vectors"]:::io
			runs["runs/ log<br/>JSONL + manifest"]:::io
			listings ~~~ index ~~~ runs
		end
		agent("LangGraph agent<br/>e1 and e2 built<br/>typed state, checkpointer"):::io
		subgraph mcp_server["Own MCP server [planned]"]
			direction TB
			search_listings("search_listings<br/>filters + ranking"):::code
			total_monthly_cost("total_monthly_cost<br/>costs.py wrapper"):::code
			create_visit_event("create_visit_event<br/>.ics file, approval"):::planned
			draft_inquiry("draft_inquiry<br/>draft only, approval"):::planned
			search_listings ~~~ total_monthly_cost ~~~ create_visit_event ~~~ draft_inquiry
		end
		local_data <--> agent
		agent -.-> mcp_server
	end

	subgraph guardrails["Guardrails"]
		direction LR
		number_check["Number check<br/>digits vs fields"]:::code
		caps["Caps<br/>4 requests, 8 steps per turn"]:::code
		no_profiling["No profiling<br/>guardrail 5, prompt rule"]:::model
		approval["Approval [planned]<br/>human approves before<br/>any write-like tool"]:::planned
		number_check ~~~ caps ~~~ no_profiling ~~~ approval
	end
	system ~~~ guardrails

	%% Empty space under the guardrails: GitHub puts its zoom buttons in the bottom-right corner.
	zoom_margin["&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;"]
	guardrails ~~~ zoom_margin


	classDef model fill:#ffe0b2,stroke:#e65100,color:#1a1a1a
	classDef code fill:#e3f2fd,stroke:#1565c0,color:#1a1a1a
	classDef planned fill:#ffffff,stroke:#757575,color:#424242,stroke-dasharray: 5 5
	classDef io fill:#f5f5f5,stroke:#9e9e9e,color:#1a1a1a
	style system fill:none,stroke:none
	style mcp_server stroke:#757575,stroke-dasharray: 5 5
	style zoom_margin fill:none,stroke:none
```

The styles of overview 1, and a dashed one for what is planned. The MCP server is not built: today the agent calls `search.py` and `costs.py` directly, and no tool writes anything. Blue is code that exists, dashed is planned.

## Legend

The styles of the two detailed diagrams below.

```mermaid
flowchart LR
	model_step("model step:<br/>sends a request to the language model"):::model
	code_step("code step:<br/>plain code, with unit tests"):::code
	planned_step("planned:<br/>not in the code yet"):::planned
	turn_outcome(["a way a turn ends"]):::outcome
	classDef model fill:#ffe0b2,stroke:#e65100,color:#1a1a1a
	classDef code fill:#e3f2fd,stroke:#1565c0,color:#1a1a1a
	classDef planned fill:#ffffff,stroke:#757575,color:#424242,stroke-dasharray: 5 5
	classDef outcome fill:#eeeeee,stroke:#616161,color:#1a1a1a
```

## 1. The agent flow

One turn of a conversation: the renter writes a message, and the agent answers with up to three listings, or with a question.

<!-- agent-flow: written by architecture_diagram.py from the graph of agent.py. Do not edit by hand. -->
```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	understand(understand)
	search(search)
	route(route)
	ask_user(ask_user)
	relax_or_narrow(relax_or_narrow)
	explain(explain)
	__end__([<p>__end__</p>]):::last
	__start__ --> understand;
	ask_user --> understand;
	relax_or_narrow -. &nbsp;ask&nbsp; .-> ask_user;
	relax_or_narrow -. &nbsp;continue&nbsp; .-> explain;
	relax_or_narrow -. &nbsp;relax&nbsp; .-> search;
	route -. &nbsp;ask&nbsp; .-> ask_user;
	route -. &nbsp;continue&nbsp; .-> explain;
	route -.-> relax_or_narrow;
	search --> route;
	understand --> search;
	explain --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
	%% Overlay, written by hand in architecture_diagram.py. Everything above is drawn by LangGraph.
	%% The label of every node: is the step the model or code.
	understand("understand [model]<br/>then check_criteria [code]")
	search("search [code]<br/>hard requirements, rules score, similarity")
	route("route [code]<br/>go on, ask the renter,<br/>or nothing found / too many")
	ask_user("ask_user [code, an interrupt]<br/>a question built in code;<br/>the renter's answer is a new turn")
	relax_or_narrow("relax_or_narrow [model + code]<br/>nothing found: the model relaxes one feature<br/>of a closed list, or asks<br/>too many: code asks to narrow")
	explain("explain [model + code]<br/>the model adds one sentence per listing<br/>code checks every number in it")
	%% Ways a turn ends. They are in the code, and are not edges of the graph.
	place_not_in_data(["place_not_in_data<br/>no search, the place is named to the renter"])
	asked(["asked<br/>the turn ends with the question,<br/>and the graph waits at ask_user"])
	without_sentence(["answered, without the sentence of the model<br/>the cards and the reasons built in code are shown"])
	understand -.->|"a place that is not in the data"| place_not_in_data;
	ask_user -.->|"the interrupt"| asked;
	explain -.->|"the number check fails, the model fails,<br/>or a cap is reached"| without_sentence;
	classDef model fill:#ffe0b2,stroke:#e65100,color:#1a1a1a
	classDef code fill:#e3f2fd,stroke:#1565c0,color:#1a1a1a
	classDef outcome fill:#eeeeee,stroke:#616161,color:#1a1a1a
	class understand,relax_or_narrow,explain model
	class search,route,ask_user code
	class place_not_in_data,asked,without_sentence outcome
```
<!-- agent-flow: end -->

How to read it:

- **The first part of the diagram is what LangGraph draws** for the compiled graph (`get_graph().draw_mermaid()`), not edited: the six nodes and their edges. A solid arrow is a fixed edge. A dotted arrow from `route` or from `relax_or_narrow` is a conditional edge: these two nodes are the decision points of the graph, and the label is the decision.
- **The rest is an overlay written by hand** in `architecture_diagram.py`: the labels, and three ways a turn ends that are not edges of the graph. All its arrows are dotted and labelled.
- **Model or code.** `understand`, `relax_or_narrow` and `explain` send a request to the language model: one each. `search`, `route` and `ask_user` are code. The model never filters and never ranks, and it never words a question to the renter.
- **`check_criteria` is not a node.** It is a step inside the node `understand`, logged on its own: code checks the model's answer (a place that is not in the data, a date that does not exist, a range upside down) before anything is searched. In the same way `check_explanation`, the number check, is a step inside `explain`, and `check_decision` is a step inside `relax_or_narrow`.
- **`route` is plain code.** It reads what the model reported in `understand` and what the search counted, and decides: `continue` to the explanation; `ask`, when the renter gave a budget without saying what it covers and the answer can add a listing (the only question that may come before the first cards); or `relax_or_narrow`, when nothing was found or more than 10 listings meet every requirement.
- **`ask_user` is a LangGraph interrupt.** The graph stops there and the turn ends with the question, which is built in code (`questions.py`). The renter's next message resumes the graph from `ask_user` and goes to `understand`, with the question next to it. That message is a new turn, with caps of its own.
- **`relax_or_narrow` has two cases.** Nothing found: code first asks "required or preferred?" about a feature the renter named with no word that makes it required, when that feature alone rules out a listing (no model request). Otherwise code offers the model the required features of a closed list (parking, balcony, elevator, storage, air conditioning), and the model relaxes one of them for this answer only (`relax`, back to `search`) or chooses to ask (`ask`). With nothing to offer, or when relaxing everything would still find nothing, code asks without a model request. Too many: code adds a narrowing question to the first three listings (`continue`), with no model request. Every question holds a count of the funnel. A budget, a place, a number of rooms, a date or a term of the rental is never relaxed by the agent.
- **The loop is bounded by the caps only:** 8 steps and 4 model requests per turn. One relaxation fits; after a second one the listings are shown without the model's sentence.
- **At most two questions in a row.** After two turns in a row that ended with a question and no result, `route` and `relax_or_narrow` ask no third one: the turn shows what the search found, and when that is nothing it says so with the numbers of the funnel. A relaxation is not a question and is not held back. The run log holds a `question_cap` step.
- **Before the graph: the length of the message.** A message longer than 1,000 characters is not read. No node runs, the renter is asked to shorten it, and a question that waits at `ask_user` keeps waiting. This check is in `Agent.turn`, not a node, so it is not drawn in either diagram.
- **Ways a turn ends that are in the code, not in the graph.** When a turn is stopped, the remaining nodes still run and do nothing, so LangGraph draws no edge for it.
  - `place_not_in_data`: the renter named a place the data does not have. Nothing is searched, and the renter is told which place.
  - `asked`: the interrupt of `ask_user`. The answer is the question alone.
  - Results without the model's sentence: when the number check rejects the model's answer, the model request fails, or a cap is reached before the explanation. The listings are still shown, with the card and the reasons that code builds.
- **Not drawn:** three more ways a turn ends: `not_understood` (the model's answer could not be used; the message is kept and read with the next one, step 3.12), `no_results` (nothing was found and a cap stopped the turn before a question, or the renter gave no requirement at all), and `limit_reached` (a cap stopped the turn before the search).
- **After the graph ends,** code builds the answer: the card of each listing, why it is in the list, what it leaves open, and which requirement was relaxed (`agent.build_answer`, `explain.cards`).

To write the diagram again after the graph changes (no model, no network):

```
python architecture_diagram.py            writes the diagram between the two markers above
python architecture_diagram.py --check    changes nothing; exits with 1 when this file is out of date
python -m pytest tests/test_architecture_diagram.py
```

## 2. Data, tools and guardrails

Left to right: the local files the agent reads, the four steps of the pipeline, and what a turn reaches. Each guardrail is a hexagon, next to what it guards. The two steps of the loop of stage e2 (`ask_user`, `relax_or_narrow`) are in diagram 1 and are not drawn here.

```mermaid
---
config:
  flowchart:
    rankSpacing: 35
    nodeSpacing: 30
---
flowchart LR
	%% The order of the boxes and of the arrows sets the layout. Look at the drawn diagram after any change here.
	%% Empty space in the bottom-right corner, where GitHub puts its zoom buttons. It holds nothing.
	zoom_margin["&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;"]
	style zoom_margin fill:none,stroke:none

	subgraph model_calls["Model calls"]
		request_caps{{"request caps [code]<br/>4 per turn, 100 per day"}}:::code
		fairness{{"no filtering or ranking<br/>by personal<br/>characteristics<br/>[rule in both prompts]"}}:::model
		llm("language model<br/>gemini-3.5-flash-lite"):::model
	end

	subgraph data_read["Local data, read"]
		listings[("listings.json<br/>200 synthetic listings")]
		index[("index/*.npy<br/>sentence embeddings")]
	end

	subgraph agent["LangGraph agent, the pipeline"]
		understand("understand<br/>[model]"):::model
		search("search<br/>[code]"):::code
		route("route<br/>[code]"):::code
		explain("explain<br/>[model + code]"):::model
		number_check{{"number check [code]<br/>on the model's sentence"}}:::code
	end

	subgraph data_written["Local data, written"]
		runs[("runs/agent-runs.jsonl<br/>the run log")]
	end

	subgraph mcp_server["MCP server [planned]"]
		search_listings("search_listings<br/>code: search.py"):::code
		total_monthly_cost("total_monthly_cost<br/>code: costs.py"):::code
		approval{{"human approval,<br/>an interrupt<br/>[planned]"}}:::planned
		create_visit_event("create_visit_event<br/>[planned, write-like]"):::planned
		draft_inquiry("draft_inquiry<br/>[planned, write-like]"):::planned
	end

	fairness ~~~ zoom_margin
	understand -->|"request"| request_caps
	explain -->|"request"| request_caps
	request_caps --> llm
	fairness --- llm
	listings -->|"read"| search
	index -->|"read"| search
	understand --> search --> route --> explain
	explain --- number_check
	explain -->|"logs"| runs
	search -.-> search_listings
	search -.-> total_monthly_cost
	approval -.-> create_visit_event
	approval -.-> draft_inquiry

	classDef model fill:#ffe0b2,stroke:#e65100,color:#1a1a1a
	classDef code fill:#e3f2fd,stroke:#1565c0,color:#1a1a1a
	classDef planned fill:#ffffff,stroke:#757575,color:#424242,stroke-dasharray: 5 5
	style mcp_server stroke:#757575,stroke-dasharray: 5 5
```

How to read it:

- **The lines.** A solid arrow is something the code does today. A dotted arrow is planned. A plain line, with no arrowhead, ties a guardrail to what it guards.
- **Everything is local except the language model.** The agent reads `ingested/seed-2126-text-v1/listings.json` (200 synthetic listings, their costs merged at ingest) and `index/seed-2126-text-v1/*.npy` (sentence embeddings of multilingual-e5-base, which runs on the CPU from a local copy). The only thing that leaves the machine is a request to the language model (gemini-3.5-flash-lite, free tier, through `llm_client.py`): two in an ordinary turn, one from `understand` and one from `explain`. A turn that relaxes a feature sends a third, from `relax_or_narrow` (not drawn), through the same caps; a turn that ends in a question sends one.
- **The run log** is `runs/agent-runs.jsonl`: one JSON line per turn, with every step of the turn. The arrow leaves `explain`, the last step, because the line is written when the turn ends.
- **The request caps** (guardrail 4 of design 9.3) are code, and every request passes them: a model step starts only if all its attempts fit under the cap of the turn (4 requests, 8 steps) and the cap of the day (100 requests). A turn that reaches a cap stops and says so.
- **The number check** (guardrail 2) is code, inside the step `explain`: every number in the model's sentence must match a field of the same listing, a value the cost code computed, a cost the extractor read from the listing's text, or a number the renter wrote. If one number has no source, no sentence of the model is shown for any listing. It checks numbers, not claims made in words.
- **Fairness** (guardrail 5) is a rule in the two prompts: people are never something to search or rank by. No code checks it. The search is not given the renter's profile.
- **The MCP server is planned.** Today the step `search` calls `search.py`, which calls `costs.py`, as Python functions. The two dotted arrows from `search` are those same calls, to the MCP tools that are planned over that code. `create_visit_event` and `draft_inquiry` do not exist; `draft_inquiry` is the first to be cut if time is short.
- **Human approval** (guardrail 3) is planned together with the first write-like tool. No tool writes anything today.
- **Not drawn:** guardrail 1 (the text of a listing is data, never instructions), and the ingest that builds `listings.json` once, offline (`ingest.py`).
- **The empty space under "Model calls" is deliberate.** GitHub puts its zoom buttons in the bottom-right corner of a diagram, and they covered that box. An invisible node (`zoom_margin`) keeps the corner empty.
