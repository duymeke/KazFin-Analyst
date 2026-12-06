"""Streamlit UI for KazFin Analyst.

    streamlit run src/app/streamlit_app.py
    USE_FAKE_AGENT=1 streamlit run src/app/streamlit_app.py   # offline demo

Tabs: Ask (question -> answer with sources), Evaluation (baseline vs agent),
About (what the assistant does and which reports it knows).
"""

from __future__ import annotations

import sys
from pathlib import Path

# Streamlit puts only this file's folder on sys.path; add the repo root so
# that `import src...` works.
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402  (installed together with streamlit)
import streamlit as st  # noqa: E402

from src.app import eval_view  # noqa: E402
from src.app.backend import (  # noqa: E402
    COMPANIES,
    MANIFEST_PATH,
    ask,
    choose_answer_fn,
    format_citation,
    load_reports,
    with_company,
)

EXAMPLE_QUESTIONS = [
    "What was Halyk Bank's net income in 2023?",
    "What was KEGOC's revenue in 2023?",
    "What were Kcell's total assets at the end of 2023?",
    "What was Kcell's net profit margin in 2024?",
]
SYMBOL = {eval_view.OK: "✅", eval_view.WRONG: "❌", eval_view.NONE: "—"}
HISTORY_LIMIT = 10

st.set_page_config(page_title="KazFin Analyst", page_icon="📊", layout="wide")
st.markdown(
    """
    <style>
      .block-container {padding-top: 2rem; max-width: 1100px;}
      .badge {display:inline-block; padding:2px 12px; border-radius:12px;
              font-size:0.85rem; font-weight:600;}
      .badge-ok {background:#dff3ea; color:#14513f;}
      .badge-no {background:#fdecc8; color:#7a4b00;}
      .chip {display:inline-block; margin:2px 6px 2px 0; padding:2px 10px;
             border-radius:10px; background:#eef2f1; font-size:0.9rem;}
    </style>
    """,
    unsafe_allow_html=True,
)

backend = choose_answer_fn()
st.session_state.setdefault("history", [])
st.session_state.setdefault("question", "")


def use_example(text: str) -> None:
    """Button callback: put an example question into the input box."""
    st.session_state["question"] = text


def render_answer(result) -> None:
    """Show one AskResult: a status badge, the answer, sources and figures."""
    if result.error:
        st.error(result.error)
        return
    answer = result.answer
    if not answer.found:
        st.markdown('<span class="badge badge-no">Not in the reports</span>', unsafe_allow_html=True)
        st.warning("The assistant did not find this data in the annual reports, so it does not guess.")
        st.caption(answer.text)
        return
    st.markdown('<span class="badge badge-ok">Found in the reports</span>', unsafe_allow_html=True)
    with st.container(border=True):
        st.markdown(answer.text)
    if answer.numbers:
        chips = "".join(
            f'<span class="chip">{f"{n:,.2f}".rstrip("0").rstrip(".")}</span>' for n in answer.numbers
        )
        st.markdown(f"**Figures mentioned**<br>{chips}", unsafe_allow_html=True)
    if answer.citations:
        st.markdown("**Sources**")
        columns = st.columns(min(len(answer.citations), 2))
        for i, c in enumerate(answer.citations):
            with columns[i % len(columns)].container(border=True):
                st.markdown(f"**{format_citation(c)}**")
                st.caption(c.source_file)
                st.write(c.snippet or "(no snippet)")
    else:
        st.caption("No sources were cited.")


def tab_ask(company: str) -> None:
    st.subheader("Ask a question")
    st.caption(
        "The assistant finds figures in the annual reports, computes ratios with calculator "
        "tools and cites the company, year and page. If the data is not there, it says so."
    )
    st.markdown("**Try an example**")
    cols = st.columns(2)
    for i, text in enumerate(EXAMPLE_QUESTIONS):
        cols[i % 2].button(text, on_click=use_example, args=(text,), use_container_width=True)

    with st.form("question_form"):
        st.text_input(
            "Question",
            key="question",
            placeholder="How did Halyk Bank's net income change from 2022 to 2023?",
        )
        submitted = st.form_submit_button("Ask", type="primary")

    if submitted:
        question = st.session_state["question"].strip()
        if not question:
            st.warning("Please type a question.")
        else:
            with st.spinner("Searching the reports..."):
                result = ask(backend.answer_fn, with_company(question, company))
            render_answer(result)
            st.session_state["history"].insert(0, (question, company, result))
            del st.session_state["history"][HISTORY_LIMIT:]

    older = st.session_state["history"][1:] if submitted else st.session_state["history"]
    if older:
        st.markdown("---")
        st.markdown("**Earlier questions**")
        for question, comp, result in older:
            with st.expander(f"{question}  ·  {comp}"):
                render_answer(result)


def render_run_header(label: str, run: dict | None) -> None:
    info = eval_view.run_info(run)
    if not info["present"]:
        st.info(f"**{label}**: no result file found yet.")
        return
    state = "complete" if info["complete"] else f"in progress ({info['answered']}/{info['total']})"
    st.markdown(f"**{label}** · {state}")
    st.caption(f"model `{info['model']}` · updated {info['updated']} · {info['file']}")


def render_metric(row: dict, comparable: bool) -> None:
    """One metric card. Before a full agent run exists, the big number is the baseline."""
    if row["baseline"] is None and row["agent"] is None:
        st.metric(row["label"], "—")
        st.caption("No questions of this kind")
        return
    if comparable and row["agent"] is not None:
        delta = None
        if row["baseline"] is not None:
            delta = f"{row['agent'] - row['baseline']:+.1f} pts vs baseline"
        st.metric(row["label"], f"{row['agent']:.0f}%", delta=delta)
        st.caption(f"Agent, {row['agent_n']} questions")
        if row["baseline"] is not None:
            st.caption(f"Baseline: {row['baseline']:.0f}% ({row['baseline_n']} questions)")
        return
    if row["baseline"] is not None:
        st.metric(row["label"], f"{row['baseline']:.0f}%")
        st.caption(f"Baseline, {row['baseline_n']} questions")
    else:
        st.metric(row["label"], "—")
    if row["agent"] is not None:
        st.caption(f"Agent trial run: {row['agent']:.0f}% on {row['agent_n']} questions (not comparable)")
    else:
        st.caption("Agent: full run pending")


def tab_evaluation() -> None:
    st.subheader("Evaluation: plain LLM vs the full assistant")
    st.caption(
        "Both runs answer the same test questions, calculated by hand from the reports. "
        "Baseline is the same LLM without report search and calculator tools."
    )
    baseline = eval_view.find_latest_run("baseline")
    agent = eval_view.find_latest_run("agent")
    if baseline is None and agent is None:
        st.info(
            f"No result files in `{eval_view.results_dir()}`. Run "
            "`python -m eval.run_eval --baseline` and `python -m eval.run_eval`."
        )
        return

    left, right = st.columns(2)
    with left:
        render_run_header("Baseline", baseline)
    with right:
        render_run_header("Agent", agent)
    if agent is None:
        st.info("The agent run is pending. Only the baseline is shown.")
    elif baseline and not eval_view.comparable(baseline, agent):
        st.warning(
            f"The agent file covers {agent.get('n_answered', 0)} of {baseline.get('n_questions', 0)} "
            "questions (a trial run), so its numbers are not compared with the baseline yet."
        )
    if baseline and agent and not eval_view.same_model(baseline, agent):
        st.warning("The two runs used different models. The comparison is not fair until both use the same one.")

    comparable = eval_view.comparable(baseline, agent)
    rows = eval_view.metric_rows(baseline, agent)
    for pair in (rows[:2], rows[2:]):
        for col, row in zip(st.columns(2), pair):
            with col.container(border=True):
                render_metric(row, comparable)

    series = {"Baseline": [r["baseline"] or 0 for r in rows]}
    colors = ["#9aa7a4"]
    if comparable:  # a trial run on a few questions is not plotted against the full baseline
        series["Agent"] = [r["agent"] or 0 for r in rows]
        colors.append("#1f6f5c")
    chart = pd.DataFrame(series, index=[r["label"] for r in rows])
    st.bar_chart(chart, y_label="% correct", stack=False, color=colors)

    by_company, by_type = st.tabs(["By company", "By question type"])
    for tab, key in ((by_company, "by_company"), (by_type, "by_type")):
        with tab:
            data = eval_view.breakdown_rows(baseline, agent, key)
            if not data:
                st.caption("No data.")
                continue
            table = pd.DataFrame(data).rename(
                columns={"group": "Group", "label": "Metric", "baseline": "Baseline %", "agent": "Agent %"}
            )
            st.dataframe(
                table[["Group", "Metric", "Baseline %", "baseline_n", "Agent %", "agent_n"]].rename(
                    columns={"baseline_n": "Baseline n", "agent_n": "Agent n"}
                ),
                hide_index=True,
                use_container_width=True,
            )

    st.markdown("### Questions")
    all_rows = eval_view.question_rows(baseline, agent)
    f1, f2, f3 = st.columns(3)
    company = f1.selectbox("Company", ["All", *sorted({r["company"] for r in all_rows})])
    qtype = f2.selectbox("Type", ["All", *sorted({r["type"] for r in all_rows})])
    only_wrong = f3.checkbox("Only questions with a wrong answer")
    shown = eval_view.filter_rows(all_rows, company, qtype, only_wrong)
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "ID": r["id"],
                    "Company": r["company"],
                    "Type": r["type"],
                    "Question": r["question"],
                    "Baseline": SYMBOL[r["baseline"]],
                    "Agent": SYMBOL[r["agent"]],
                }
                for r in shown
            ]
        ),
        hide_index=True,
        use_container_width=True,
    )
    if shown:
        chosen = st.selectbox("Compare the answers to a question", [r["id"] for r in shown])
        row = next(r for r in shown if r["id"] == chosen)
        st.markdown(f"**{row['question']}**")
        a, b = st.columns(2)
        with a.container(border=True):
            st.markdown(f"**Baseline** {SYMBOL[row['baseline']]}")
            st.write(row["baseline_answer"] or "(no answer yet)")
        with b.container(border=True):
            st.markdown(f"**Agent** {SYMBOL[row['agent']]}")
            st.write(row["agent_answer"] or "(no answer yet)")


def tab_about() -> None:
    st.subheader("About KazFin Analyst")
    st.markdown(
        "- **Retrieval**: finds the relevant passages and tables in the annual reports (RAG).\n"
        "- **Calculator tools**: ratios (ROE, ROA, margin, debt-to-equity, growth) come from Python "
        "functions. The language model never does the arithmetic.\n"
        "- **Citations**: every figure has a company, year and page.\n"
        "- **Refusal**: if the reports do not contain the data, the assistant says so."
    )
    reports = load_reports(MANIFEST_PATH)
    if reports:
        st.markdown("**Reports in the index**")
        st.dataframe(
            pd.DataFrame(reports).rename(columns={"company": "Company", "year": "Year", "file": "File"}),
            hide_index=True,
            use_container_width=True,
        )
    st.caption("Answers are not investment advice.")


with st.sidebar:
    st.title("📊 KazFin Analyst")
    st.caption("Annual reports of companies listed on KASE")
    company = st.selectbox("Company", COMPANIES, help="Limits the search to one company.")
    if backend.is_fake:
        st.warning(f"Demo mode: answers are FAKE ({backend.reason}).")
    else:
        st.success("Connected to the real agent.")

ask_tab, eval_tab, about_tab = st.tabs(["Ask", "Evaluation", "About"])
with ask_tab:
    tab_ask(company)
with eval_tab:
    tab_evaluation()
with about_tab:
    tab_about()
