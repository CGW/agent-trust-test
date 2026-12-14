#!/bin/bash
cd /home/claude/clickhouse-agent-trust-test && . .venv/bin/activate
export CH_TARGET=cloud AGENT_MODEL=claude-haiku-5-5
python run_quiz.py --run HB2 --prompt cheatsheet_v2 --only E01,E02,E03,E04,E05,E06,E07,E08,E09,E10,M01,M02,M03,M04,M05,M06,M07,M08,M09,M10,T01,T02,T03,T04,T05,T06,T07,T08,T09,T10,H01,H02,H04,H05,H06,H07,H08,H09,H10
python run_quiz.py --run HC2 --prompt doublecheck_v2 --only E01,E02,E03,E04,E05,E06,E07,E08,E09,E10,M01,M02,M03,M04,M05,M06,M07,M08,M09,M10,T01,T02,T03,T04,T05,T06,T07,T08,T09,T10,H01,H02,H04,H05,H06,H07,H08,H09,H10
echo CHAIN_DONE
