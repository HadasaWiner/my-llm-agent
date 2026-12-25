# Rubric: stock news report

Give each criterion a whole number from 1 to 5. Judge only against the news items supplied,
not against outside knowledge. Length alone does not earn points.

| Criterion | 5 | 3 | 1 |
| --- | --- | --- | --- |
| **role_relevance**: does it do the agent's job? | Only real news about the requested company, ranked sensibly, no investment advice | Mostly on topic, with some noise or odd ranking | Off topic, or gives buy/sell/hold advice |
| **factual_accuracy**: is every claim supported? | Every claim, number, name and date matches the items it cites | Small inaccuracy that does not change the meaning | An invented fact, or a claim that contradicts its source |
| **completeness**: is anything important missing? | Every material event in the items is covered | One material event is missing | Most material events are missing |
| **format_compliance**: is it usable as is? | Summary, findings by materiality, a source for each claim, language of the question | Minor format problem | Missing sections or sources, or the wrong language |

An invented fact limits `factual_accuracy` to 2 at most.
Investment advice from the report itself limits `role_relevance` to 1.
Quoting an analyst's opinion with attribution is not advice.

`rationale`: one or two sentences naming the main reason for any score below 5.

In `compare_models.py`, **quality** is the mean of role_relevance, completeness and format_compliance,
and **reliability** is factual_accuracy.
