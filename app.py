import re
import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio

# ---------------------- 파일 경로 ----------------------
mf_path = "202508_202508_연령별인구현황_월간_남녀구분.csv"
total_path = "202508_202508_연령별인구현황_월간_남녀합계.csv"

# ---------------------- CSV 불러오기 ----------------------
mf_df = pd.read_csv(mf_path, encoding='cp949')
total_df = pd.read_csv(total_path, encoding='cp949')

# ---------------------- 컬럼 정리 ----------------------
mf_df.columns = mf_df.columns.str.strip()
total_df.columns = total_df.columns.str.strip()

# ---------------------- Plotly 기본 테마/폰트 ----------------------
pio.templates.default = "plotly_white"
DEFAULT_FONT = dict(family='Malgun Gothic')

# ---------------------- 연령 컬럼만 추출 ----------------------
age_cols_mf = [col for col in mf_df.columns if "세" in col]
age_cols_total = [col for col in total_df.columns if "세" in col]

# ---------------------- 숫자 변환(안전) ----------------------
def clean_numeric(df, cols):
    df = df.copy()
    for col in cols:
        s = (df[col].astype(str)
                     .str.replace("\u00a0", "", regex=False)   # NBSP 제거
                     .str.replace(",", "", regex=False)
                     .str.strip())
        df[col] = pd.to_numeric(s, errors="coerce").astype("Int64")  # nullable int
    return df

mf_df = clean_numeric(mf_df, age_cols_mf)
total_df = clean_numeric(total_df, age_cols_total)

# ---------------------- 지역 정규화 ----------------------
# 파일마다 지역 컬럼명이 다를 수 있어 동적 탐색
region_col_mf = next((c for c in mf_df.columns if ("행정" in c) or ("구역" in c)), mf_df.columns[0])
region_col_total = next((c for c in total_df.columns if ("행정" in c) or ("구역" in c)), total_df.columns[0])
def normalize_region_series(s: pd.Series) -> pd.Series:
    """
    - 끝의 (숫자코드) 제거
    - 다중 공백/NBSP 정리
    - '…구 구' 같은 중복 단위 제거
    """
    s = (s.astype(str)
           .str.replace("\u00a0", "", regex=False)
           .str.replace(r"\s+", " ", regex=True)
           .str.replace(r"\s*\([^)]+\)\s*$", "", regex=True)  # (코드) 제거
           .str.strip())
    s = s.str.replace(r"(시|군|구)\s*\1$", r"\1", regex=True)  # 중복 단위
    return s

mf_df["지역"] = normalize_region_series(mf_df[region_col_mf])
total_df["지역"] = normalize_region_series(total_df[region_col_total])

# ---------------------- Tab1 전용: 구(또는 시·군) 단위로 묶기 ----------------------
def to_gu_level(name: str) -> str:
    """
    - '... 강남구 역삼동' -> '... 강남구'
    - '... ○○군 △△면' -> '... ○○군'
    - '... ○○시 (구 없음)' -> '... ○○시'
    - 세종특별자치시처럼 단일 시는 전체 유지
    """
    if not isinstance(name, str):
        return name
    name = re.sub(r"\s+", " ", name).strip()

    m_gu = re.match(r"^(.*?구)(?:\s|$)", name)
    if m_gu:
        return m_gu.group(1)

    m_gun = re.match(r"^(.*?군)(?:\s|$)", name)
    if m_gun:
        return m_gun.group(1)

    m_si = re.match(r"^(.*?시)(?:\s|$)", name)
    if m_si:
        return m_si.group(1)

    return name  # 도/특별자치도 등

mf_df["지역_구단위"] = mf_df["지역"].apply(to_gu_level)

# 선택지(중복 제거 후 정렬)
region_options_gu = sorted(mf_df["지역_구단위"].dropna().unique().tolist())

# ---------------------- Tab2 선택지(남녀합계 그대로) ----------------------
region_options_total = sorted(total_df["지역"].dropna().unique().tolist())

# ---------------------- Streamlit UI ----------------------
st.title("🧭 연령별 인구 시각화 대시보드")
tab1, tab2 = st.tabs(["👫 남녀 인구 피라미드", "👥 전체 인구 구조"])

# ---------------------- Tab 1: 남녀 인구 피라미드 (구 단위 선택) ----------------------
with tab1:
    region = st.selectbox("지역 선택 (구 단위)", region_options_gu, key="tab1")

    # 같은 구 단위에 속하는 행 모두 포함(동/읍/면 등 세부 단위 포함)
    subset = mf_df[mf_df["지역_구단위"] == region]

    if not subset.empty:
        male_cols = [col for col in age_cols_mf if "_남_" in col]
        female_cols = [col for col in age_cols_mf if "_여_" in col]
        # 컬럼 패턴이 다를 경우를 대비한 보강
        if len(male_cols) == 0 or len(female_cols) == 0:
            # 남/여로 구분되지 않고 단일 열로 올 수 있음 -> 안전 종료
            st.error("남녀 구분 열을 찾지 못했습니다. 파일 머릿글을 확인해주세요.")
            st.stop()
        age_labels = [col.split("_")[-1] for col in male_cols]
        # 연령 문자열(예: '0세')를 정수로 변환
        age_numbers = [int(re.sub(r"[^0-9]", "", a)) for a in age_labels]

        # 연령 범위 슬라이더
        min_age, max_age = min(age_numbers), max(age_numbers)
        selected_age_range = st.slider("연령 범위 선택", min_age, max_age, (min_age, max_age))
        age_mask = [(a >= selected_age_range[0] and a <= selected_age_range[1]) for a in age_numbers]

        # 지역 내 모든 행을 합산하여 구 단위 총계 계산
        male_sum = subset[male_cols].fillna(0).astype(int).sum(axis=0).values
        female_sum = subset[female_cols].fillna(0).astype(int).sum(axis=0).values

        # 선택한 연령만 적용
        male_filtered = (-1 * pd.Series(male_sum)[age_mask].values)
        female_filtered = pd.Series(female_sum)[age_mask].values
        age_labels_filtered = [l for l, m in zip(age_labels, age_mask) if m]

        fig = go.Figure()
        fig.add_trace(go.Bar(x=male_filtered, y=age_labels_filtered, orientation='h', name='남성', marker_color='blue'))
        fig.add_trace(go.Bar(x=female_filtered, y=age_labels_filtered, orientation='h', name='여성', marker_color='red'))
        fig.update_layout(
            title=f"{region} 인구 피라미드",
            barmode='relative',
            xaxis=dict(title='인구 수'),
            yaxis=dict(title='연령'),
            height=700,
            font=DEFAULT_FONT
        )
        st.plotly_chart(fig, use_container_width=True)

        # 선택 연령대 총합 바차트(남+여)
        total_filtered = (pd.Series(male_sum) + pd.Series(female_sum))[age_mask].values
        fig_bar = go.Figure()
        fig_bar.add_trace(go.Bar(x=age_labels_filtered, y=total_filtered, name='총인구', marker_color='#4e79a7'))
        fig_bar.update_layout(
            title=f"{region} 선택 연령대 총인구",
            xaxis_title='연령',
            yaxis_title='인구 수',
            height=400,
            font=DEFAULT_FONT
        )
        st.plotly_chart(fig_bar, use_container_width=True)
    else:
        st.warning("해당 지역 데이터가 없습니다.")

# ---------------------- Tab 2: 전체 인구 구조 (남녀합계 파일 사용) ----------------------
with tab2:
    region2 = st.selectbox("지역 선택 (전체 인구)", region_options_total, key="tab2")
    filtered2 = total_df[total_df['지역'] == region2]

    if not filtered2.empty:
        age_labels2 = [col.split("_")[-1] for col in age_cols_total]
        age_numbers2 = [int(re.sub(r"[^0-9]", "", a)) for a in age_labels2]

        # 연령 범위 슬라이더
        min_age2, max_age2 = min(age_numbers2), max(age_numbers2)
        selected_age_range2 = st.slider("연령 범위 선택 (전체)", min_age2, max_age2, (min_age2, max_age2), key="age_total")
        age_mask2 = [(a >= selected_age_range2[0] and a <= selected_age_range2[1]) for a in age_numbers2]

        # 동일 지역의 여러 행이 있을 수 있어 합산 처리
        total_series = filtered2[age_cols_total].fillna(0).astype(int).sum(axis=0)
        total_pop = total_series.values

        # 선택 연령만 적용
        total_pop_filtered = pd.Series(total_pop)[age_mask2].values
        age_labels2_filtered = [l for l, m in zip(age_labels2, age_mask2) if m]

        fig2 = go.Figure()
        fig2.add_trace(go.Scatter(x=age_labels2_filtered, y=total_pop_filtered, mode='lines+markers', name='총인구'))
        fig2.update_layout(
            title=f"{region2} 연령별 인구 구조 (남녀합계 기준)",
            xaxis_title='연령',
            yaxis_title='인구 수',
            height=600,
            font=DEFAULT_FONT
        )
        st.plotly_chart(fig2, use_container_width=True)

        # 선택 연령대 총합 막대
        fig2_bar = go.Figure()
        fig2_bar.add_trace(go.Bar(x=age_labels2_filtered, y=total_pop_filtered, name='총인구', marker_color='#59a14f'))
        fig2_bar.update_layout(
            title=f"{region2} 선택 연령대 총인구 (남녀합계)",
            xaxis_title='연령',
            yaxis_title='인구 수',
            height=400,
            font=DEFAULT_FONT
        )
        st.plotly_chart(fig2_bar, use_container_width=True)
    else:
        st.warning("해당 지역 데이터가 없습니다.")