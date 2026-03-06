import streamlit as st
import pandas as pd
from Sourcing_bot_final import run_search

st.set_page_config(page_title="The Sourcerer", layout="wide")

st.title("🧙 The Sourcerer")
st.caption("AI-powered candidate discovery")

col1, col2 = st.columns(2)

with col1:
    job_title = st.text_input("Job Title")
    primary_skills = st.text_input("Primary Skills (comma separated)")
    location = st.text_input("Location")
    max_results = st.number_input("Max Results", min_value=5, max_value=50, value=10)

with col2:
    secondary_skills = st.text_input("Secondary Skills (comma separated)")
    target_companies = st.text_input("Target Companies (comma separated)")
    exclude_companies = st.text_input("Exclude Companies (comma separated)")

job_description = st.text_area("Optional Job Description / Notes")

if st.button("Run Search"):

    st.subheader("Search Inputs")

    st.write("**Job Title:**", job_title)
    st.write("**Primary Skills:**", primary_skills)
    st.write("**Secondary Skills:**", secondary_skills)
    st.write("**Location:**", location)
    st.write("**Target Companies:**", target_companies)
    st.write("**Exclude Companies:**", exclude_companies)
    st.write("**Job Description / Notes:**", job_description)
    st.write("**Max Results:**", max_results)

    st.subheader("Generated Search Query")

    query_parts = []

    if job_title:
        query_parts.append(f'"{job_title}"')

    if primary_skills:
        for skill in primary_skills.split(","):
            query_parts.append(f'"{skill.strip()}"')

    if secondary_skills:
        for skill in secondary_skills.split(","):
            query_parts.append(f'"{skill.strip()}"')

    if location:
        query_parts.append(f'"{location}"')

    if target_companies:
        for company in target_companies.split(","):
            query_parts.append(f'"{company.strip()}"')

    if exclude_companies:
        for company in exclude_companies.split(","):
            query_parts.append(f'-"{company.strip()}"')

    query = " ".join(query_parts)

    st.code(query)

    st.subheader("Candidate Results")

    results = run_search(
        job_title,
        primary_skills,
        secondary_skills,
        location,
        target_companies,
        exclude_companies,
        max_results
    )

    df = pd.DataFrame(results)

    st.dataframe(df, use_container_width=True)

    csv = df.to_csv(index=False).encode("utf-8")

    st.download_button(
        "Download Results CSV",
        data=csv,
        file_name="sourcerer_results.csv",
        mime="text/csv"
    )
