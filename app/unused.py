    # ---------------- Treemap ----------------
    # df_treemap = (
    #     positions.groupby(["secteur_base", "leaf_name"], dropna=False)["value_today"]
    #     .sum()
    #     .reset_index()
    # )
    #
    # total = df_treemap["value_today"].sum()
    # df_treemap["pct_total"] = df_treemap["value_today"] / total
    #
    # fig_treemap = px.treemap(
    #     df_treemap,
    #     path=["secteur_base", "leaf_name"],
    #     values="value_today",
    #     custom_data=["value_today", "pct_total"],
    #     color="pct_total",
    #     color_continuous_scale=px.colors.sequential.Blues,
    #     branchvalues="total"
    # )
    #
    # fig_treemap.update_traces(
    #     texttemplate="%{label}<br>%{customdata[0]:,.0f} CAD<br>%{customdata[1]:.2%}",
    #     textposition="middle center"
    # )
    #
    # fig_treemap.update_layout(margin=dict(t=30, l=0, r=0, b=0))
    # st.plotly_chart(fig_treemap, width="stretch")
# def prepare_sectors_and_plot(px, positions):
#
#     # ---------------- Sunburst ----------------
#     df_sun = (
#         positions.groupby(["secteur_base", "leaf_name"], dropna=False)["value_today"]
#         .sum()
#         .reset_index()
#     )
#
#     df_sun["root"] = "Total"
#     
#     colors = monochrome_palette_strong(PALETTE["primary"], n=df_sun["secteur_base"].nunique())
#
#     fig_sun = pxpress.sunburst(
#         df_sun,
#         path=["root", "secteur_base", "leaf_name"],
#         values="value_today",
#         color_discrete_sequence=colors,
#     )
#
#     fig_sun.update_traces(
#         texttemplate="%{label}<br>%{percentRoot:.2%}",
#         textinfo="label+text",
#         root_color="#000000",
#         hovertemplate="%{label}<br>%{value:,.0f} CAD<br>Pct total: %{percentRoot:.2%}<extra></extra>"
#     )
#
#     fig_sun.update_layout(
#         margin=dict(t=40, l=0, r=0, b=0),
#     )
#     
#     st.plotly_chart(fig_sun, width="stretch")

# import streamlit as st
# import pandas as pd
#
# def plot_transactions_table(transactions: pd.DataFrame):
#     # Colonnes attendues
#     expected_cols = [
#         "Trade Date",
#         "Name",
#         "Ticker",
#         "Action",
#         "Quantity",
#         "Price",
#         "Security Type",
#     ]
#
#     # Ne garder que les colonnes présentes
#     cols = [c for c in expected_cols if c in transactions.columns]
#     df = transactions[cols].copy()
#
#     # Parsing date si présent
#     if "Trade Date" in df.columns:
#         df["Trade Date"] = pd.to_datetime(df["Trade Date"], errors="coerce")
#
#     # Tri par date décroissante
#     if "Trade Date" in df.columns:
#         df = df.sort_values("Trade Date", ascending=False)
#
#     # Format d’affichage
#     format_dict = {}
#     if "Price" in df.columns:
#         format_dict["Price"] = "{:.2f}"
#     if "Quantity" in df.columns:
#         format_dict["Quantity"] = "{:.0f}"
#
#     st.subheader("Transactions")
#     st.dataframe(
#         df,
#         use_container_width=True,
#         hide_index=True,
#         column_config={
#             "Trade Date": st.column_config.DateColumn("Date"),
#             "Name": st.column_config.TextColumn("Nom"),
#             "Ticker": st.column_config.TextColumn("Ticker"),
#             "Action": st.column_config.TextColumn("Action"),
#             "Quantity": st.column_config.NumberColumn("Quantité"),
#             "Price": st.column_config.NumberColumn("Prix"),
#             "Security Type": st.column_config.TextColumn("Type"),
#         },
#     )
#
