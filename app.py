"""SecureFolio AI Streamlit application."""

import base64
import os
import time
from pathlib import Path
from uuid import uuid4

import streamlit as st
from dotenv import load_dotenv
from pypdf import PdfReader

from core.llm_agent import assess_job_fit, answer_visitor_question, draft_project_update
from core.models import PortfolioItem, PortfolioStore, VisibilityTier, filter_items_for_visitor
from core.sanitizer import sanitize_untrusted_text
from core.supabase_auth import (
    create_conversation,
    create_supabase_client,
    is_configured,
    list_conversations,
    load_messages,
    save_message,
    sign_in,
    sign_out,
    sign_up,
)


BASE_DIR = Path(__file__).resolve().parent
DATA_PATH = BASE_DIR / "data" / "portfolio.json"
BACKGROUND_PATH = BASE_DIR / "assets" / "images" / "portfolio-background.jpeg"
HERO_PATH = BASE_DIR / "assets" / "images" / "securefolio-hero.png"
SECURITY_REVIEW_VERSION = 3

CATEGORY_ICONS = {
    "about": ":material/person:",
    "project": ":material/rocket_launch:",
    "skills": ":material/terminal:",
    "experience": ":material/work_history:",
    "education": ":material/school:",
    "case study": ":material/analytics:",
    "contact": ":material/alternate_email:",
}
ROLE_STARTER_QUESTIONS = {
    "Public": {
        ":blue[:material/person:] Professional overview": (
            "Give me a concise overview of Van's publicly available experience."
        ),
        ":violet[:material/rocket_launch:] Public projects": (
            "Which public projects best demonstrate Van's technical strengths?"
        ),
        ":green[:material/security:] Security experience": (
            "What public evidence shows Van's security and AI experience?"
        ),
    },
    "Signed in": {
        ":blue[:material/work_history:] Enterprise experience": (
            "Summarize Van's enterprise system design experience."
        ),
        ":violet[:material/account_tree:] Architecture skills": (
            "Which authorized projects demonstrate architecture and integration skills?"
        ),
        ":green[:material/verified:] Role strengths": (
            "What are Van's strongest documented qualifications for a senior technical role?"
        ),
    },
    "Selected visitor": {
        ":blue[:material/security:] Security-role skills": (
            "Summarize Van's top 3 technical skills for a security role."
        ),
        ":violet[:material/rocket_launch:] Best matching projects": (
            "Which authorized projects best support Van's fit for an AI security role?"
        ),
        ":green[:material/contact_mail:] Contact & availability": (
            "Show the authorized contact details and availability."
        ),
    },
    "Owner": {
        ":blue[:material/analytics:] Portfolio strengths": (
            "Summarize the strongest evidence across the full portfolio."
        ),
        ":violet[:material/find_in_page:] Evidence gaps": (
            "What important career claims lack supporting portfolio evidence?"
        ),
        ":green[:material/edit_note:] Improvement ideas": (
            "Suggest three portfolio improvements using only the authorized records."
        ),
    },
}
load_dotenv(BASE_DIR / ".env")


@st.cache_data
def load_store(path: str, modified_at: float) -> PortfolioStore:
    del modified_at
    return PortfolioStore.model_validate_json(Path(path).read_text(encoding="utf-8"))


def save_store(store: PortfolioStore) -> None:
    DATA_PATH.write_text(store.model_dump_json(indent=2), encoding="utf-8")
    load_store.clear()


def clear_owner_workflow_state() -> None:
    """Clear results that belong to the previously selected source file."""
    st.session_state["owner_security_review"] = None
    st.session_state["owner_draft"] = None
    st.session_state["owner_draft_error"] = None


def read_upload(uploaded_file) -> str:
    if uploaded_file.type == "application/pdf":
        reader = PdfReader(uploaded_file)
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    return uploaded_file.getvalue().decode("utf-8", errors="replace")


@st.cache_data(show_spinner=False)
def encode_image(path: str, modified_at: float) -> str:
    """Return a cached Base64 representation of a local background image."""
    del modified_at
    return base64.b64encode(Path(path).read_bytes()).decode("ascii")


def stream_chat_response(text: str):
    """Yield a completed response in readable chunks for a conversational reveal."""
    words = text.split()
    for start in range(0, len(words), 7):
        yield " ".join(words[start : start + 7]) + (" " if start + 7 < len(words) else "")
        time.sleep(0.018)


def set_background(image_path: Path) -> None:
    """Apply the local portfolio artwork as a fixed full-page background."""
    encoded = encode_image(str(image_path), image_path.stat().st_mtime)
    st.html(
        f"""
        <style>
        .stApp {{
            background-image:
                linear-gradient(rgba(248, 251, 255, 0.18), rgba(248, 251, 255, 0.18)),
                url("data:image/jpeg;base64,{encoded}");
            background-size: cover;
            background-position: center;
            background-attachment: fixed;
        }}
        </style>
        """
    )


st.set_page_config(page_title="SecureFolio AI", page_icon=":material/security:", layout="wide")
st.html(BASE_DIR / "styles.css")
set_background(BACKGROUND_PATH)
st.session_state.setdefault("visitor_messages", [])
st.session_state.setdefault("owner_draft", None)
st.session_state.setdefault("owner_draft_error", None)
st.session_state.setdefault("owner_security_review", None)
st.session_state.setdefault("access_mode", "Public")
st.session_state.setdefault("active_conversation_id", None)
st.session_state.setdefault("auth_notice", None)
supabase_ready = is_configured()
if supabase_ready and "supabase_client" not in st.session_state:
    st.session_state["supabase_client"] = create_supabase_client()
auth_client = st.session_state.get("supabase_client")
auth_user = None
if auth_client:
    try:
        auth_response = auth_client.auth.get_user()
        auth_user = auth_response.user if auth_response else None
    except Exception:
        auth_user = None
existing_security_review = st.session_state.get("owner_security_review")
if existing_security_review and existing_security_review.get("version") != SECURITY_REVIEW_VERSION:
    st.session_state["owner_security_review"] = None
    st.session_state["owner_draft"] = None
    st.session_state["owner_draft_error"] = None
store = load_store(str(DATA_PATH), DATA_PATH.stat().st_mtime)

with st.sidebar:
    with st.container(key="sidebar_molecules"):
        st.html(
            """
            <svg class="sidebar-molecule-field" viewBox="0 0 320 900"
                 preserveAspectRatio="xMidYMid slice" aria-hidden="true">
              <g class="molecule-layer molecule-layer-a">
                <g class="molecule-bonds">
                  <line x1="18" y1="90" x2="104" y2="42" />
                  <line x1="104" y1="42" x2="178" y2="118" />
                  <line x1="178" y1="118" x2="286" y2="72" />
                  <line x1="36" y1="248" x2="122" y2="190" />
                  <line x1="122" y1="190" x2="222" y2="260" />
                  <line x1="222" y1="260" x2="306" y2="205" />
                  <line x1="122" y1="190" x2="178" y2="118" />
                </g>
                <g class="molecule-nodes">
                  <circle cx="18" cy="90" r="5" /><circle cx="104" cy="42" r="8" />
                  <circle cx="178" cy="118" r="6" /><circle cx="286" cy="72" r="4" />
                  <circle cx="36" cy="248" r="6" /><circle cx="122" cy="190" r="5" />
                  <circle cx="222" cy="260" r="8" /><circle cx="306" cy="205" r="5" />
                </g>
              </g>
              <g class="molecule-layer molecule-layer-b">
                <g class="molecule-bonds">
                  <line x1="4" y1="430" x2="82" y2="356" />
                  <line x1="82" y1="356" x2="170" y2="420" />
                  <line x1="170" y1="420" x2="294" y2="370" />
                  <line x1="28" y1="610" x2="116" y2="540" />
                  <line x1="116" y1="540" x2="210" y2="624" />
                  <line x1="210" y1="624" x2="314" y2="550" />
                  <line x1="170" y1="420" x2="116" y2="540" />
                  <line x1="54" y1="790" x2="150" y2="724" />
                  <line x1="150" y1="724" x2="274" y2="800" />
                  <line x1="210" y1="624" x2="150" y2="724" />
                </g>
                <g class="molecule-nodes molecule-nodes-delayed">
                  <circle cx="4" cy="430" r="5" /><circle cx="82" cy="356" r="8" />
                  <circle cx="170" cy="420" r="5" /><circle cx="294" cy="370" r="7" />
                  <circle cx="28" cy="610" r="4" /><circle cx="116" cy="540" r="7" />
                  <circle cx="210" cy="624" r="6" /><circle cx="314" cy="550" r="4" />
                  <circle cx="54" cy="790" r="7" /><circle cx="150" cy="724" r="5" />
                  <circle cx="274" cy="800" r="8" />
                </g>
              </g>
            </svg>
            """
        )
    st.title(":material/shield_lock: SecureFolio AI")
    st.caption("A permission-aware portfolio and AI assistant")
    st.subheader("Account")
    if not supabase_ready:
        st.info(
            "Sign-in is temporarily unavailable because the Supabase connection "
            "has not been configured on this deployment.",
            icon=":material/cloud_off:",
        )
        st.caption("Guest chat remains available. Saved history requires Supabase.")
    elif auth_user:
        st.success(f"Signed in as {auth_user.email}", icon=":material/verified_user:")
        if st.button("Sign out", icon=":material/logout:", width="stretch"):
            sign_out(auth_client)
            st.session_state.pop("supabase_client", None)
            st.session_state["active_conversation_id"] = None
            st.session_state["visitor_messages"] = []
            st.rerun()
    else:
        auth_mode = st.segmented_control(
            "Authentication",
            ("Sign in", "Create account"),
            default="Sign in",
            label_visibility="collapsed",
            width="stretch",
        )
        with st.form("authentication_form"):
            account_email = st.text_input("Email", icon=":material/mail:")
            account_password = st.text_input(
                "Password", type="password", icon=":material/key:"
            )
            submit_auth = st.form_submit_button(
                auth_mode, type="primary", width="stretch"
            )
        if submit_auth:
            try:
                if not account_email.strip() or not account_password:
                    raise ValueError("Enter both an email address and password.")
                if auth_mode == "Sign in":
                    response = sign_in(auth_client, account_email, account_password)
                    if not response.user:
                        raise RuntimeError("Supabase did not return a signed-in user.")
                    st.session_state["auth_notice"] = "Signed in successfully."
                    st.rerun()
                else:
                    response = sign_up(auth_client, account_email, account_password)
                    if response.session:
                        st.session_state["auth_notice"] = "Account created and signed in."
                        st.rerun()
                    st.info("Check your email to confirm the account, then sign in.")
            except Exception as exc:
                st.error(f"Authentication failed: {exc}")

    if st.session_state.get("auth_notice"):
        st.success(st.session_state.pop("auth_notice"))

    owner_email = os.getenv("OWNER_EMAIL", "").strip().casefold()
    signed_in_email = (auth_user.email or "").strip() if auth_user else ""
    is_owner = bool(auth_user and owner_email and signed_in_email.casefold() == owner_email)
    access_mode = "Owner" if is_owner else ("Signed in" if auth_user else "Public")
    effective_email = signed_in_email or None
    st.caption(f"Access level: {access_mode}")


allowed_items = filter_items_for_visitor(store, effective_email, is_owner)
portfolio_tab, chat_tab, owner_tab = st.tabs(
    ["Portfolio", "Visitor Chat", "Owner Agent Studio"],
    key="main_navigation_tabs",
)

with portfolio_tab:
    with st.container(key="portfolio_hero"):
        hero_copy, hero_visual = st.columns([1.05, 1], gap="large", vertical_alignment="center")
        with hero_copy:
            st.html(
                """
                <div class="hero-eyebrow">
                    <span class="hero-status-dot"></span>
                    AI SYSTEMS · CLOUD · SECURITY
                </div>
                <h1 class="hero-title">Engineering intelligent systems<br>
                    <span>that earn trust.</span>
                </h1>
                <p class="hero-lede">
                    Van Lam is an AI Systems Architect building secure agent workflows,
                    production cloud platforms, and human-centered intelligent products.
                </p>
                <div class="hero-chip-row">
                    <span>Multi-agent AI</span>
                    <span>Secure RAG</span>
                    <span>Cloud architecture</span>
                </div>
                """
            )
            action_one, action_two = st.columns(2)
            with action_one:
                st.link_button(
                    "Explore GitHub",
                    "https://github.com/silenttundre",
                    icon=":material/code:",
                    width="stretch",
                )
            with action_two:
                st.link_button(
                    "Connect on LinkedIn",
                    "https://www.linkedin.com/in/van-lam-ab38a42a9/",
                    icon=":material/person_add:",
                    width="stretch",
                )
        with hero_visual:
            st.image(
                str(HERO_PATH),
                caption="AI architecture · cloud systems · defense in depth",
                width="stretch",
            )

        metric_one, metric_two, metric_three = st.columns(3)
        metric_one.metric("Engineering experience", "20+ years")
        metric_two.metric("AI & cloud focus", "Production systems")
        metric_three.metric("Portfolio access", access_mode)

    st.html(
        f"""
        <div class="section-heading">
            <div>
                <span class="section-kicker">SELECTED WORK</span>
                <h2>Experience with evidence</h2>
            </div>
            <span class="access-count">{len(allowed_items)} authorized records</span>
        </div>
        """
    )
    for item in allowed_items:
        with st.container(border=True, key=f"portfolio_card_{item.id}"):
            st.caption(f"{item.category.upper()} · {item.visibility.value.replace('_', ' ').title()}")
            st.subheader(
                item.title,
                icon=CATEGORY_ICONS.get(item.category.lower(), ":material/article:"),
            )
            st.write(item.content)
            links = []
            if item.repo_url:
                links.append(f"[Repository]({item.repo_url})")
            if item.demo_url:
                links.append(f"[Live demo]({item.demo_url})")
            if links:
                st.markdown(" · ".join(links))

with chat_tab:
    chat_title, chat_tools = st.columns([4, 1], vertical_alignment="center")
    with chat_title:
        st.html(
            """
            <div class="chat-product-heading">
              <span class="chat-product-mark" aria-hidden="true">S</span>
              <div>
                <h2>SecureFolio Assistant</h2>
                <p><span class="chat-online-dot"></span>Online · Answers from authorized portfolio evidence</p>
              </div>
            </div>
            """
        )

    job_fit_request = None
    run_fit_check = False
    with chat_tools:
        if st.button(
            "New chat",
            icon=":material/edit_square:",
            width="stretch",
            key="new_visitor_chat",
        ):
            st.session_state["active_conversation_id"] = None
            st.session_state["visitor_messages"] = []
            st.rerun()
        if access_mode in ("Signed in", "Owner"):
            with st.popover(
                "Job fit analysis",
                icon=":material/work:",
                help="Compare a job description with authorized portfolio evidence.",
            ):
                st.caption(
                    "Compare a role with portfolio evidence available to your account."
                )
                with st.form("job_fit_form", clear_on_submit=False):
                    job_description = st.text_area(
                        "Job requirements",
                        height=180,
                        max_chars=4_000,
                        placeholder="Paste the job description here…",
                        key="job_fit_description",
                    )
                    run_fit_check = st.form_submit_button(
                        "Analyze fit",
                        icon=":material/compare_arrows:",
                        type="primary",
                    )
                if run_fit_check:
                    job_fit_request = job_description.strip()

    st.divider()
    history_persistence_available = False
    if auth_user and auth_client:
        try:
            conversations = list_conversations(auth_client)
            history_persistence_available = True
        except Exception as exc:
            conversations = []
            st.warning(
                "Saved chat history is temporarily unavailable. "
                "You can still use the chatbot in this browser session."
            )
            st.caption(f"History service detail: {exc}")
        conversation_by_id = {item["id"]: item for item in conversations}
        conversation_options = [None, *conversation_by_id]
        current_id = st.session_state.get("active_conversation_id")
        current_index = (
            conversation_options.index(current_id)
            if current_id in conversation_options
            else 0
        )
        selected_id = st.selectbox(
            "Conversation",
            conversation_options,
            index=current_index,
            format_func=lambda value: (
                "New conversation"
                if value is None
                else conversation_by_id[value]["title"]
            ),
            disabled=not history_persistence_available,
        )
        st.session_state["active_conversation_id"] = selected_id
        if history_persistence_available:
            try:
                messages = (
                    load_messages(auth_client, selected_id) if selected_id else []
                )
            except Exception as exc:
                history_persistence_available = False
                messages = st.session_state["visitor_messages"]
                st.warning(f"Using browser-only chat history: {exc}")
        else:
            selected_id = None
            messages = st.session_state["visitor_messages"]
    else:
        selected_id = None
        messages = st.session_state["visitor_messages"]
        st.info(
            "You can chat as a guest. Sign in to save and reopen your conversation history.",
            icon=":material/history:",
        )

    chat_transcript = st.container(
        key="visitor_chat_transcript",
        height=480,
        border=False,
        autoscroll=True,
    )
    with chat_transcript:
        if not messages:
            st.html(
                """
                <div class="chat-empty-state">
                  <span class="chat-empty-icon" aria-hidden="true">S</span>
                  <h3>How can I help?</h3>
                  <p>Ask about experience, projects, technical skills, or role fit.</p>
                </div>
                """
            )
        for message_index, message in enumerate(messages):
            role = message["role"]
            avatar = ":material/person:" if role == "user" else ":material/smart_toy:"
            with st.container(key=f"chat_row_{role}_{message_index}"):
                with st.chat_message(role, avatar=avatar):
                    st.markdown(message["content"])

    question = None
    if not messages:
        starter_questions = ROLE_STARTER_QUESTIONS[access_mode]
        suggestion_slot = st.empty()
        selected_question = suggestion_slot.pills(
            "Suggested questions",
            tuple(starter_questions),
            label_visibility="collapsed",
            key="visitor_question_suggestions",
        )
        if selected_question:
            question = starter_questions[selected_question]

    with st.container(key="visitor_chat_composer"):
        submitted_question = st.chat_input(
            "Ask about Van's experience, projects, or skills",
            submit_mode="disable",
            key="visitor_only_chat_input",
        )
    if submitted_question:
        question = submitted_question

    if question:
        history_before_question = [
            {"role": item["role"], "content": item["content"]} for item in messages
        ]
        with chat_transcript:
            with st.container(key="chat_row_user_pending"):
                with st.chat_message("user", avatar=":material/person:"):
                    st.markdown(question)
        message_persisted = False
        if auth_user and auth_client and history_persistence_available:
            try:
                if not selected_id:
                    conversation = create_conversation(
                        auth_client, auth_user.id, question
                    )
                    selected_id = conversation["id"]
                    st.session_state["active_conversation_id"] = selected_id
                save_message(auth_client, selected_id, auth_user.id, "user", question)
                message_persisted = True
            except Exception as exc:
                history_persistence_available = False
                st.warning(
                    "Your question could not be saved, but the chatbot will still answer it."
                )
                st.caption(f"History service detail: {exc}")
        if not message_persisted:
            st.session_state["visitor_messages"].append(
                {"role": "user", "content": question}
            )

        with chat_transcript:
            with st.container(key="chat_row_assistant_pending"):
                with st.chat_message("assistant", avatar=":material/smart_toy:"):
                    with st.status(
                        ":shimmer[Reviewing portfolio evidence]",
                        type="compact",
                    ) as assistant_status:
                        cleaned_question, flagged, alerts = sanitize_untrusted_text(
                            question, max_chars=2_000
                        )
                        if flagged:
                            answer = (
                                "The question was blocked by the pre-LLM security gate. "
                                + " ".join(alerts)
                            )
                            assistant_status.update(
                                label="Security review completed",
                                state="error",
                            )
                        else:
                            try:
                                answer = answer_visitor_question(
                                    cleaned_question,
                                    allowed_items,
                                    chat_history=history_before_question,
                                )
                                assistant_status.update(
                                    label="Reviewed authorized portfolio evidence",
                                    state="complete",
                                )
                            except Exception as exc:
                                answer = f"The AI request could not be completed: {exc}"
                                assistant_status.update(
                                    label="The assistant could not complete this request",
                                    state="error",
                                )
                    st.write_stream(stream_chat_response(answer))

        if message_persisted:
            try:
                save_message(
                    auth_client, selected_id, auth_user.id, "assistant", answer
                )
            except Exception as exc:
                st.warning(f"The answer was generated but could not be saved: {exc}")
                st.session_state["visitor_messages"].append(
                    {"role": "assistant", "content": answer}
                )
                message_persisted = False
        else:
            st.session_state["visitor_messages"].append(
                {"role": "assistant", "content": answer}
            )
        st.rerun()

    if run_fit_check and not job_fit_request:
        st.warning("Paste a job description before running the fit check.")
    elif job_fit_request:
        display_request = f"Job-description fit check:\n\n{job_fit_request}"
        job_fit_persisted = False
        if auth_user and auth_client and history_persistence_available:
            try:
                if not selected_id:
                    conversation = create_conversation(
                        auth_client, auth_user.id, "Job-description fit check"
                    )
                    selected_id = conversation["id"]
                    st.session_state["active_conversation_id"] = selected_id
                save_message(
                    auth_client, selected_id, auth_user.id, "user", display_request
                )
                job_fit_persisted = True
            except Exception as exc:
                st.warning(
                    "The analysis will continue, but this request could not be saved."
                )
                st.caption(f"History service detail: {exc}")
        if not job_fit_persisted:
            st.session_state["visitor_messages"].append(
                {"role": "user", "content": display_request}
            )

        cleaned_description, flagged, alerts = sanitize_untrusted_text(
            job_fit_request, max_chars=4_000
        )
        if flagged:
            answer = (
                "The job description was blocked by the pre-LLM security gate. "
                + " ".join(alerts)
            )
        else:
            try:
                with st.spinner("Comparing the role with authorized portfolio data…"):
                    answer = assess_job_fit(cleaned_description, allowed_items)
            except Exception as exc:
                answer = f"The AI request could not be completed: {exc}"

        if job_fit_persisted:
            try:
                save_message(
                    auth_client, selected_id, auth_user.id, "assistant", answer
                )
            except Exception as exc:
                st.warning(f"The analysis could not be saved: {exc}")
                st.session_state["visitor_messages"].append(
                    {"role": "assistant", "content": answer}
                )
                job_fit_persisted = False
        else:
            st.session_state["visitor_messages"].append(
                {"role": "assistant", "content": answer}
            )
        st.rerun()

with owner_tab:
    st.header("Owner Agent Studio")
    if not is_owner:
        st.warning("Sign in with the configured owner account to use the drafting and publishing workflow.")
    else:
        st.write("Upload notes → sanitize → draft → preview → approve and publish")
        uploaded_file = st.file_uploader(
            "Project notes or README",
            type=("txt", "md", "pdf"),
            key="owner_source_file",
            on_change=clear_owner_workflow_state,
        )
        pasted_notes = st.text_area("Or paste project notes", height=180)
        if st.button("Sanitize and draft", type="primary", icon=":material/auto_awesome:"):
            raw_notes = read_upload(uploaded_file) if uploaded_file else pasted_notes
            cleaned_notes, flagged, alerts = sanitize_untrusted_text(raw_notes)
            if not cleaned_notes:
                st.session_state["owner_security_review"] = None
                st.session_state["owner_draft"] = None
                st.session_state["owner_draft_error"] = None
                st.error("Add project notes before creating a draft.")
            elif flagged:
                st.session_state["owner_security_review"] = {
                    "version": SECURITY_REVIEW_VERSION,
                    "status": "blocked",
                    "alerts": alerts,
                    "cleaned_source": None,
                }
                st.session_state["owner_draft"] = None
                st.session_state["owner_draft_error"] = None
            else:
                st.session_state["owner_security_review"] = {
                    "version": SECURITY_REVIEW_VERSION,
                    "status": "passed",
                    "alerts": alerts,
                    "cleaned_source": cleaned_notes,
                }
                st.session_state["owner_draft_error"] = None
                try:
                    with st.spinner("Drafting an update for owner review…"):
                        st.session_state["owner_draft"] = draft_project_update(cleaned_notes)
                except Exception as exc:
                    st.session_state["owner_draft"] = None
                    st.session_state["owner_draft_error"] = str(exc)

        security_review = st.session_state.get("owner_security_review")
        if security_review:
            if security_review["status"] == "blocked":
                st.error(
                    "Security review failed. The source was blocked before reaching the LLM."
                )
                for alert in security_review["alerts"]:
                    st.warning(alert)
            elif st.session_state.get("owner_draft_error"):
                st.warning(
                    "Security scan passed, but draft generation failed. "
                    "No draft was created."
                )
                st.error(
                    "The AI request could not be completed: "
                    f"{st.session_state['owner_draft_error']}"
                )
                with st.expander("Review sanitized source"):
                    st.code(security_review["cleaned_source"], language=None)
            else:
                st.success(
                    "Security scan passed and the draft was created successfully."
                )
                for alert in security_review["alerts"]:
                    st.info(alert)
                with st.expander("Review sanitized source"):
                    st.code(security_review["cleaned_source"], language=None)

        if st.session_state.get("owner_draft"):
            edited_draft = st.text_area(
                "Preview and edit",
                value=st.session_state["owner_draft"],
                height=240,
            )
            title = st.text_input("Portfolio title", value="New project update")
            visibility = st.selectbox(
                "Visibility",
                tuple(VisibilityTier),
                format_func=lambda tier: tier.value.replace("_", " ").title(),
            )
            if st.button("Approve and publish", icon=":material/publish:"):
                store.items.append(
                    PortfolioItem(
                        id=f"project-{uuid4().hex[:10]}",
                        category="project",
                        title=title,
                        content=edited_draft,
                        visibility=visibility,
                    )
                )
                save_store(store)
                st.session_state.pop("owner_draft", None)
                st.session_state.pop("owner_draft_error", None)
                st.session_state.pop("owner_security_review", None)
                st.success("Approved update published to the local portfolio store.")
                st.rerun()

