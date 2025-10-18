Game Play

Draft-day one-liner

Before each of your turns, run:

source .venv/bin/activate
python src/build_context.py --update-for-pick --live-draftresults --live-teams

First move 

python src/build_context.py \
  --live-draftresults --live-teams \
  --update-for-pick --recommend --emit-prompts --refresh-players

On update

python src/build_context.py \
  --live-draftresults --live-teams \
  --update-for-pick --recommend --emit-prompts

Outputs:
	•	data/ready_for_pick.json – snapshot to feed into any prompt
	•	data/recommendations.json – ranked suggestions with scores & reasons
	•	Also updates context_for_draft.json and the live Yahoo JSON files
data/
  ready_for_pick.json        # snapshot for reasoning
  recommendations.json       # ranked picks with reasons
  prompt_quick.txt           # 10-second paste prompt (uses recommendations)
  prompt_full.txt            # rich prompt (uses ready_for_pick + context snippets)





  LEAGUE ?= 461.l.386172

init:
\tpython src/switch_league.py --league-key $(LEAGUE) --refresh-players --build-context --recommend --emit-prompts

pick:
\tpython src/build_context.py --league-key $(LEAGUE) --live-draftresults --live-teams --update-for-pick --recommend --emit-prompts