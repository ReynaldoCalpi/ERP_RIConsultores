from datetime import datetime
import io
import json
import pandas as pd
import streamlit as st

# --- CONFIGURACIÓN INICIAL DE LA PÁGINA ---
st.set_page_config(
    page_title="RI ERP Cloud",
    page_icon="💼",
    layout="wide",
    initial_sidebar_state="expanded",
)


# --- UTILIDADES DE EXPORTACIÓN (EXCEL Y PDF NATIVO SIN DEPENDENCIAS EXTERNAS) ---
def generar_excel_bytes(sheets_dict: dict) -> bytes:
    """Genera un archivo .xlsx en memoria a partir de un diccionario {nombre_hoja: DataFrame}."""
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        for sheet_name, df in sheets_dict.items():
            safe_name = str(sheet_name)[:31]
            df_to_write = df if isinstance(df, pd.DataFrame) else pd.DataFrame(df)
            if df_to_write.empty:
                pd.DataFrame({"Aviso": ["Sin registros"]}).to_excel(writer, sheet_name=safe_name, index=False)
            else:
                df_to_write.to_excel(writer, sheet_name=safe_name, index=False)
    output.seek(0)
    return output.getvalue()


def _escapar_pdf(texto: str) -> str:
    """Escapa caracteres especiales para PDF 1.4 estándar (Latin-1)."""
    limpio = str(texto).replace("—", "-").replace("–", "-").replace("“", '"').replace("”", '"').replace("’", "'")
    limpio = limpio.encode("latin-1", errors="replace").decode("latin-1")
    return limpio.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def generar_pdf_bytes(titulo: str, subtitulo: str, lineas: list[str]) -> bytes:
    """Genera un PDF multipágina limpio con fuente Helvetica estándar."""
    lineas_por_pagina = 46
    chunks = [lineas[i : i + lineas_por_pagina] for i in range(0, max(len(lineas), 1), lineas_por_pagina)]

    objetos = []
    # Obj 1: Catalog, Obj 2: Pages, Obj 3: Font
    objetos.append("1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    page_obj_ids = []
    next_obj_id = 4

    content_objs = []
    for idx, chunk in enumerate(chunks):
        page_id = next_obj_id
        content_id = next_obj_id + 1
        next_obj_id += 2
        page_obj_ids.append(page_id)

        ops = ["BT", "/F1 12 Tf", "45 755 Td", f"({_escapar_pdf(titulo)}) Tj", "0 -16 Td", "/F1 9 Tf", f"({_escapar_pdf(subtitulo)}) Tj", "0 -18 Td"]
        for line in chunk:
            ops.append(f"({_escapar_pdf(line)}) Tj")
            ops.append("0 -14 Td")
        ops.append("ET")
        stream_data = "\n".join(ops)
        stream_bytes = stream_data.encode("latin-1", errors="replace")

        content_objs.append(
            f"{content_id} 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n{stream_data}\nendstream\nendobj\n"
        )
        objetos.append(
            f"{page_id} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>\nendobj\n"
        )

    kids_str = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    pages_obj = f"2 0 obj\n<< /Type /Pages /Kids [{kids_str}] /Count {len(page_obj_ids)} >>\nendobj\n"
    font_obj = "3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"

    all_objs = [objetos[0], pages_obj, font_obj] + objetos[1:] + content_objs
    pdf_header = "%PDF-1.4\n"
    body = ""
    offsets = [0]
    current_pos = len(pdf_header.encode("latin-1"))

    # Reordenar offsets exactamente por número de objeto
    obj_map = {}
    for raw in all_objs:
        obj_num = int(raw.split(" ", 1)[0])
        obj_map[obj_num] = raw

    ordered_ids = sorted(obj_map.keys())
    body_parts = []
    pos = len(pdf_header.encode("latin-1"))
    xref_offsets = {oid: 0 for oid in ordered_ids}
    for oid in ordered_ids:
        xref_offsets[oid] = pos
        chunk_str = obj_map[oid]
        body_parts.append(chunk_str)
        pos += len(chunk_str.encode("latin-1"))

    xref_start = pos
    max_id = max(ordered_ids)
    xref_lines = [f"xref", f"0 {max_id + 1}", "0000000000 65535 f "]
    for i in range(1, max_id + 1):
        off = xref_offsets.get(i, 0)
        xref_lines.append(f"{off:010d} 00000 n ")

    trailer = (
        f"trailer\n<< /Size {max_id + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_start}\n%%EOF"
    )
    pdf_full = pdf_header + "".join(body_parts) + "\n".join(xref_lines) + "\n" + trailer
    return pdf_full.encode("latin-1", errors="replace")


from typing import List, Optional, Tuple
import pandas as pd
import streamlit as st


def render_bloque_impresion_html(
    titulo: str,
    subtitulo: str,
    df_tabla: Optional[pd.DataFrame] = None,
    resumen_cards: Optional[List[Tuple[str, str]]] = None,
    altura: int = 380,
):
    """Renderiza una vista imprimible profesional con tarjetas de resumen y tabla HTML."""
    cards_html = ""
    if resumen_cards:
        cards_items = "".join(
            f"""
            <div style="flex: 1; min-width: 140px; border: 1px solid #E5E7EB; border-radius: 6px; padding: 8px 10px; background: #F9FAFB;">
                <div style="font-size: 10px; color: #6B7280; text-transform: uppercase;">{etiqueta}</div>
                <div style="font-size: 14px; font-weight: bold; color: #111827; margin-top: 2px;">{valor}</div>
            </div>
            """
            for etiqueta, valor in resumen_cards
        )
        cards_html = f'<div style="display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px;">{cards_items}</div>'

    cols_moneda = ("$", "Debe", "Haber", "Saldo", "Total", "Diferencia", "Fondo", "Contado", "Costo", "Precio", "Gravado", "IVA", "Utilidad", "Ingresos", "Gastos")

    tabla_html = ""
    if df_tabla is not None and not df_tabla.empty:
        ths = "".join(
            f"<th style='border: 1px solid #CBD5E1; background: #1E3A8A; color: #FFFFFF; padding: 6px 8px; text-align: left; font-size: 11px;'>{col}</th>"
            for col in df_tabla.columns
        )
        trs_list = []
        for idx, (_, row) in enumerate(df_tabla.iterrows()):
            bg = "#FFFFFF" if idx % 2 == 0 else "#F8FAFC"
            tds_cells = []
            for col, val in zip(df_tabla.columns, row):
                if pd.isna(val):
                    celda_str = ""
                elif isinstance(val, (int, float)) and any(k in str(col) for k in cols_moneda):
                    celda_str = f"${float(val):,.2f}"
                else:
                    celda_str = str(val)
                tds_cells.append(
                    f"<td style='border: 1px solid #E2E8F0; padding: 5px 8px; font-size: 11px; color: #1F2937;'>{celda_str}</td>"
                )
            trs_list.append(f"<tr style='background: {bg};'>{''.join(tds_cells)}</tr>")
        tabla_html = f"""
        <div style="overflow-x: auto;">
            <table style="width: 100%; border-collapse: collapse; margin-top: 4px;">
                <thead><tr>{ths}</tr></thead>
                <tbody>{''.join(trs_list)}</tbody>
            </table>
        </div>
        """
    else:
        tabla_html = "<p style='color: #6B7280; font-size: 12px;'>No hay filas detalladas para mostrar en este reporte.</p>"

    html = f"""
    <style>
        @media print {{
            body {{ margin: 0; padding: 10px; }}
            .no-print {{ display: none !important; }}
            .print-container {{ border: none !important; padding: 0 !important; }}
        }}
    </style>
    <div class="print-container" style="font-family: 'Segoe UI', Arial, sans-serif; padding: 16px; border: 1px solid #CBD5E1; border-radius: 8px; background: #FFFFFF; color: #111827;">
        <div style="display: flex; justify-content: space-between; align-items: flex-start; border-bottom: 2px solid #1E3A8A; padding-bottom: 10px; margin-bottom: 12px;">
            <div>
                <h3 style="margin: 0; color: #1E3A8A; font-size: 16px;">{titulo}</h3>
                <div style="color: #4B5563; font-size: 12px; margin-top: 2px;">{subtitulo}</div>
            </div>
            <button class="no-print" onclick="window.print()" style="padding: 7px 14px; background: #1E3A8A; color: #FFFFFF; border: none; border-radius: 5px; font-size: 12px; font-weight: 600; cursor: pointer;">
                🖨️ Imprimir Reporte
            </button>
        </div>
        {cards_html}
        {tabla_html}
    </div>
    """
    st.components.v1.html(html, height=altura, scrolling=True)


# --- CONECTOR BASE PARA FUTURA API DE FACTURACIÓN ELECTRÓNICA (MH EL SALVADOR) ---
class HaciendaDTEConnector:
    """Interfaz preparada para conectar en el futuro con la API DTE del Ministerio de Hacienda."""

    def __init__(self, ambiente: str = "pruebas", endpoint_url: str = "", token: str = ""):
        self.ambiente = ambiente
        self.endpoint_url = endpoint_url
        self.token = token

    def construir_payload_dte(self, tipo_dte: str, emisor: dict, receptor: dict, fecha: str, items_df: pd.DataFrame, total_gravado: float, iva: float, total_pagar: float) -> dict:
        return {
            "ambiente": self.ambiente,
            "tipoDte": tipo_dte.split(" - ")[0],
            "fechaEmision": str(fecha),
            "emisor": {
                "nit": emisor.get("nit", ""),
                "nrc": emisor.get("nrc", ""),
                "nombre": emisor.get("razon_social", ""),
            },
            "receptor": receptor,
            "cuerpoDocumento": items_df.to_dict(orient="records") if not items_df.empty else [],
            "resumen": {
                "totalGravada": round(float(total_gravado), 2),
                "totalIva": round(float(iva), 2),
                "totalPagar": round(float(total_pagar), 2),
            },
        }

    def enviar_dte_futuro(self, payload: dict) -> dict:
        """
        Gancho listo para integrar `requests.post(self.endpoint_url, json=payload, headers=...)`
        cuando se active la conexión directa con el Ministerio de Hacienda.
        """
        if not self.endpoint_url or not self.token:
            return {
                "conectado_api_real": False,
                "estado": "LISTO_PARA_CONEXION_API",
                "mensaje": "Estructura DTE generada. Configure URL de API y Token MH para transmisión en vivo.",
                "sello_recepcion": f"PENDIENTE-MH-{datetime.now().strftime('%Y%m%d%H%M%S')}",
            }
        return {
            "conectado_api_real": False,
            "estado": "MODO_PREPARADO",
            "mensaje": "Conector listo para invocar endpoint configurado en futuras versiones.",
            "sello_recepcion": f"SIM-MH-{datetime.now().strftime('%Y%m%d%H%M%S')}",
        }


# --- INICIALIZACIÓN DE VARIABLES DE ESTADO ---
if "authenticated" not in st.session_state:
    st.session_state.authenticated = False
if "username" not in st.session_state:
    st.session_state.username = ""

# Base de datos de perfiles de empresas por usuario/NIT
if "empresas_config" not in st.session_state:
    st.session_state.empresas_config = {
        "06140806831121": {
            "razon_social": "Carteras Lily S.A. de C.V.",
            "nombre_comercial": "Carteras Lily",
            "nit": "0614-080683-112-1",
            "nrc": "123456-7",
            "giro": "Venta de Artículos de Marroquinería y Accesorios",
            "direccion": "San Salvador, El Salvador",
            "telefono": "+503 2222-2222",
            "correo": "ventas@carteraslily.com",
            "web": "www.carteraslily.com",
            "token_mh": "",
            "ambiente_mh": "pruebas",
            "url_api_mh": "",
        }
    }

# Inventario inicial adaptado al giro de marroquinería y accesorios
if "inventario_db" not in st.session_state:
    st.session_state.inventario_db = pd.DataFrame([
        {"SKU": "LILY-001", "Descripción": "Cartera Artesanal de Cuero", "Stock": 25.0, "Costo ($)": 15.0, "Precio Unidad ($)": 35.0, "Precio Mayoreo ($)": 28.0, "Precio Especial ($)": 25.0},
        {"SKU": "LILY-002", "Descripción": "Morral Casual", "Stock": 30.0, "Costo ($)": 12.0, "Precio Unidad ($)": 28.0, "Precio Mayoreo ($)": 22.0, "Precio Especial ($)": 20.0},
        {"SKU": "LILY-003", "Descripción": "Bandolera Exec", "Stock": 20.0, "Costo ($)": 18.0, "Precio Unidad ($)": 40.0, "Precio Mayoreo ($)": 32.0, "Precio Especial ($)": 28.0},
        {"SKU": "LILY-004", "Descripción": "Cartera Pistera", "Stock": 40.0, "Costo ($)": 8.0, "Precio Unidad ($)": 18.0, "Precio Mayoreo ($)": 14.0, "Precio Especial ($)": 12.0},
        {"SKU": "LILY-005", "Descripción": "Cartera Estilo OH", "Stock": 15.0, "Costo ($)": 25.0, "Precio Unidad ($)": 55.0, "Precio Mayoreo ($)": 45.0, "Precio Especial ($)": 40.0},
        {"SKU": "LILY-006", "Descripción": "Cartera Estilo CK", "Stock": 15.0, "Costo ($)": 28.0, "Precio Unidad ($)": 60.0, "Precio Mayoreo ($)": 50.0, "Precio Especial ($)": 45.0},
        {"SKU": "LILY-007", "Descripción": "Sombrero de Sol / Moda", "Stock": 18.0, "Costo ($)": 10.0, "Precio Unidad ($)": 22.0, "Precio Mayoreo ($)": 17.0, "Precio Especial ($)": 15.0},
        {"SKU": "LILY-008", "Descripción": "Gorras Casuales", "Stock": 35.0, "Costo ($)": 5.0, "Precio Unidad ($)": 12.0, "Precio Mayoreo ($)": 9.0, "Precio Especial ($)": 8.0},
        {"SKU": "LILY-009", "Descripción": "Mochila Escolar / Urbana", "Stock": 22.0, "Costo ($)": 20.0, "Precio Unidad ($)": 45.0, "Precio Mayoreo ($)": 38.0, "Precio Especial ($)": 33.0},
    ])

if "items_dte" not in st.session_state:
    st.session_state.items_dte = pd.DataFrame(columns=["SKU", "Cantidad", "Descripción", "Precio Unitario", "Ventas Gravadas"])

if "historial_dte" not in st.session_state:
    st.session_state.historial_dte = pd.DataFrame(
        columns=["Fecha", "Tipo DTE", "Receptor", "NIT/NRC", "Condición", "Gravado ($)", "IVA ($)", "Total ($)", "Estado API MH"]
    )

# Catálogo de cuentas inspirado en lógica de reportes financieros de Business Central
if "catalogo_cuentas" not in st.session_state:
    st.session_state.catalogo_cuentas = pd.DataFrame([
        {"Código": "1000", "Cuenta": "ACTIVO", "Categoría BC": "Activo", "Tipo Cuenta": "Encabezado", "Grupo Reporte": "Balance General", "Naturaleza": "Deudora"},
        {"Código": "1101", "Cuenta": "Efectivo y Equivalentes / Caja General", "Categoría BC": "Activo", "Tipo Cuenta": "Registro", "Grupo Reporte": "Activo Corriente", "Naturaleza": "Deudora"},
        {"Código": "1105", "Cuenta": "Cuentas por Cobrar Clientes", "Categoría BC": "Activo", "Tipo Cuenta": "Registro", "Grupo Reporte": "Activo Corriente", "Naturaleza": "Deudora"},
        {"Código": "1110", "Cuenta": "Inventarios de Mercadería", "Categoría BC": "Activo", "Tipo Cuenta": "Registro", "Grupo Reporte": "Activo Corriente", "Naturaleza": "Deudora"},
        {"Código": "1199", "Cuenta": "Total Activo Corriente", "Categoría BC": "Activo", "Tipo Cuenta": "Total", "Grupo Reporte": "Balance General", "Naturaleza": "Deudora"},
        {"Código": "2000", "Cuenta": "PASIVO", "Categoría BC": "Pasivo", "Tipo Cuenta": "Encabezado", "Grupo Reporte": "Balance General", "Naturaleza": "Acreedora"},
        {"Código": "2101", "Cuenta": "Cuentas por Pagar Proveedores", "Categoría BC": "Pasivo", "Tipo Cuenta": "Registro", "Grupo Reporte": "Pasivo Corriente", "Naturaleza": "Acreedora"},
        {"Código": "2105", "Cuenta": "Débito Fiscal IVA por Pagar", "Categoría BC": "Pasivo", "Tipo Cuenta": "Registro", "Grupo Reporte": "Pasivo Corriente", "Naturaleza": "Acreedora"},
        {"Código": "3000", "Cuenta": "PATRIMONIO", "Categoría BC": "Patrimonio", "Tipo Cuenta": "Encabezado", "Grupo Reporte": "Balance General", "Naturaleza": "Acreedora"},
        {"Código": "3101", "Cuenta": "Capital Social", "Categoría BC": "Patrimonio", "Tipo Cuenta": "Registro", "Grupo Reporte": "Patrimonio", "Naturaleza": "Acreedora"},
        {"Código": "3105", "Cuenta": "Utilidades / Pérdidas Acumuladas y del Ejercicio", "Categoría BC": "Patrimonio", "Tipo Cuenta": "Registro", "Grupo Reporte": "Patrimonio", "Naturaleza": "Acreedora"},
        {"Código": "4000", "Cuenta": "INGRESOS OPERACIONALES", "Categoría BC": "Ingresos", "Tipo Cuenta": "Encabezado", "Grupo Reporte": "Estado de Resultados", "Naturaleza": "Acreedora"},
        {"Código": "4101", "Cuenta": "Ventas Gravadas", "Categoría BC": "Ingresos", "Tipo Cuenta": "Registro", "Grupo Reporte": "Ingresos por Ventas", "Naturaleza": "Acreedora"},
        {"Código": "5000", "Cuenta": "COSTOS Y GASTOS", "Categoría BC": "Costos", "Tipo Cuenta": "Encabezado", "Grupo Reporte": "Estado de Resultados", "Naturaleza": "Deudora"},
        {"Código": "5101", "Cuenta": "Costo de Ventas", "Categoría BC": "Costos", "Tipo Cuenta": "Registro", "Grupo Reporte": "Costo de Ventas", "Naturaleza": "Deudora"},
        {"Código": "6101", "Cuenta": "Gastos de Operación y Administración", "Categoría BC": "Gastos", "Tipo Cuenta": "Registro", "Grupo Reporte": "Gastos Operativos", "Naturaleza": "Deudora"},
    ])

if "libro_diario" not in st.session_state:
    st.session_state.libro_diario = pd.DataFrame(columns=["Partida", "Fecha", "Código", "Cuenta", "Debe", "Haber", "Concepto", "Mayorizada"])

if "cierres_contables" not in st.session_state:
    st.session_state.cierres_contables = pd.DataFrame(columns=["Fecha Cierre", "Periodo", "Ingresos ($)", "Costos y Gastos ($)", "Utilidad/Perdida ($)", "Estado"])

if "caja_sesion" not in st.session_state:
    st.session_state.caja_sesion = {"abierta": False, "fondo_inicial": 0.0, "turno": "Turno 1", "responsable": ""}

if "cortes_caja_historial" not in st.session_state:
    st.session_state.cortes_caja_historial = pd.DataFrame(
        columns=["Fecha/Hora", "Turno", "Responsable", "Fondo Inicial ($)", "Efectivo Contado ($)", "Diferencia ($)", "Observaciones"]
    )


def registrar_partida_contable(fecha_op, concepto: str, lineas: list[tuple[str, str, float, float]], mayorizar: bool = True):
    """Agrega una partida completa al libro diario y opcionalmente la deja mayorizada."""
    df_diario = st.session_state.libro_diario.copy()
    num_partida = len(df_diario["Partida"].unique()) + 1 if not df_diario.empty and "Partida" in df_diario.columns else 1
    partida_id = f"PTD-{datetime.now().strftime('%Y%m%d')}-{num_partida:03d}"

    nuevas_filas = []
    for cod, cuenta, debe, haber in lineas:
        if round(float(debe), 2) > 0 or round(float(haber), 2) > 0:
            nuevas_filas.append({
                "Partida": partida_id,
                "Fecha": str(fecha_op),
                "Código": str(cod),
                "Cuenta": str(cuenta),
                "Debe": round(float(debe), 2),
                "Haber": round(float(haber), 2),
                "Concepto": concepto,
                "Mayorizada": "Sí" if mayorizar else "No",
            })
    if nuevas_filas:
        st.session_state.libro_diario = pd.concat([df_diario, pd.DataFrame(nuevas_filas)], ignore_index=True)
    return partida_id


def calcular_mayor_y_estados():
    """Calcula libro mayor, balance general y estado de resultados a partir del catálogo y libro diario."""
    cat = st.session_state.catalogo_cuentas.copy()
    diario = st.session_state.libro_diario.copy()

    if diario.empty:
        cat["Debe Acumulado ($)"] = 0.0
        cat["Haber Acumulado ($)"] = 0.0
        cat["Saldo ($)"] = 0.0
        return cat, 0.0, 0.0, 0.0, 0.0, 0.0

    mayorizado = diario[diario["Mayorizada"] == "Sí"] if "Mayorizada" in diario.columns else diario
    base_mov = mayorizado if not mayorizado.empty else diario

    agrupado = base_mov.groupby(["Código", "Cuenta"], as_index=False)[["Debe", "Haber"]].sum()

    # Unir cuentas registradas que no estuvieran explícitamente en catálogo
    for _, r in agrupado.iterrows():
        if r["Código"] not in set(cat["Código"]):
            cat = pd.concat([
                cat,
                pd.DataFrame([{
                    "Código": r["Código"],
                    "Cuenta": r["Cuenta"],
                    "Categoría BC": "Activo",
                    "Tipo Cuenta": "Registro",
                    "Grupo Reporte": "General",
                    "Naturaleza": "Deudora",
                }])
            ], ignore_index=True)

    cat = cat.merge(agrupado[["Código", "Debe", "Haber"]], on="Código", how="left")
    cat["Debe Acumulado ($)"] = cat["Debe"].fillna(0.0).round(2)
    cat["Haber Acumulado ($)"] = cat["Haber"].fillna(0.0).round(2)
    cat.drop(columns=["Debe", "Haber"], inplace=True)

    def _saldo(row):
        if row["Tipo Cuenta"] != "Registro":
            return 0.0
        if row.get("Naturaleza") == "Acreedora":
            return round(row["Haber Acumulado ($)"] - row["Debe Acumulado ($)"], 2)
        return round(row["Debe Acumulado ($)"] - row["Haber Acumulado ($)"], 2)

    cat["Saldo ($)"] = cat.apply(_saldo, axis=1)

    total_ingresos = float(cat[cat["Categoría BC"] == "Ingresos"]["Saldo ($)"].sum())
    total_costos = float(cat[cat["Categoría BC"] == "Costos"]["Saldo ($)"].sum())
    total_gastos = float(cat[cat["Categoría BC"] == "Gastos"]["Saldo ($)"].sum())
    utilidad_neta = round(total_ingresos - total_costos - total_gastos, 2)

    total_activo = float(cat[cat["Categoría BC"] == "Activo"]["Saldo ($)"].sum())
    total_pasivo = float(cat[cat["Categoría BC"] == "Pasivo"]["Saldo ($)"].sum())
    total_patrimonio = float(cat[cat["Categoría BC"] == "Patrimonio"]["Saldo ($)"].sum()) + utilidad_neta

    return cat, total_activo, total_pasivo, total_patrimonio, total_ingresos, utilidad_neta


def login_screen():
    st.markdown("<h2 style='text-align: center; color: #1E3A8A;'>RI Consultores - ERP Cloud</h2>", unsafe_allow_html=True)
    st.markdown("<p style='text-align: center; color: #6B7280;'>Sistema Integral de Gestión Empresarial y Tributaria</p>", unsafe_allow_html=True)

    col1, col2, col3 = st.columns([1, 1.2, 1])
    with col2:
        with st.form("login_form"):
            st.subheader("Acceso al Sistema")
            user = st.text_input("Usuario / NIT o Empresa")
            password = st.text_input("Contraseña", type="password")
            submit = st.form_submit_button("Ingresar")

            if submit:
                if user and password:
                    st.session_state.authenticated = True
                    st.session_state.username = user
                    if user not in st.session_state.empresas_config:
                        st.session_state.empresas_config[user] = {
                            "razon_social": f"Empresa de {user}",
                            "nombre_comercial": "Mi Negocio",
                            "nit": user,
                            "nrc": "000000-0",
                            "giro": "Comercio General",
                            "direccion": "El Salvador",
                            "telefono": "0000-0000",
                            "correo": "correo@empresa.com",
                            "web": "www.empresa.com",
                            "token_mh": "",
                            "ambiente_mh": "pruebas",
                            "url_api_mh": "",
                        }
                    st.rerun()
                else:
                    st.error("Por favor, ingrese sus credenciales.")


def render_facturacion():
    st.subheader("🧾 Emisión y Control de Documentos Tributarios Electrónicos (DTE)")
    config_actual = st.session_state.empresas_config.get(st.session_state.username, {})

    tab1, tab2, tab3 = st.tabs(["Emisión de DTE", "Historial y Sello", "⚙️ Configuración de Empresa (Emisor)"])

    with tab1:
        st.markdown("### Generar Nuevo Documento (Descuenta Stock Automáticamente)")

        col1, col2 = st.columns(2)
        with col1:
            tipo_dte = st.selectbox(
                "Tipo de DTE",
                ["01 - Factura", "03 - Comprobante de Crédito Fiscal (CCF)", "14 - Factura de Sujeto Excluido", "05 - Nota de Crédito"],
            )
            cliente_nombre = st.text_input("Nombre / Razón Social del Receptor")
            cliente_nit = st.text_input("NIT / DUI / NRC del Receptor")

        with col2:
            fecha_emision = st.date_input("Fecha de Emisión", datetime.now())
            condicion_operacion = st.selectbox("Condición de la Operación", ["Contado", "Crédito", "Otro"])

        st.markdown("---")
        st.markdown("#### Selección de Ítems (Compatible con Scanner de Código de Barras)")

        if st.session_state.inventario_db.empty:
            st.warning("No hay productos en el inventario.")
        else:
            with st.form("form_item_inventario"):
                opciones_sku = st.session_state.inventario_db["SKU"] + " - " + st.session_state.inventario_db["Descripción"]
                prod_seleccionado = st.selectbox("Seleccionar Artículo o Escanear SKU", options=opciones_sku)

                tipo_precio_sel = st.selectbox("Tipo de Precio a Aplicar", ["Precio Unidad ($)", "Precio Mayoreo ($)", "Precio Especial ($)"])
                cant = st.number_input("Cantidad a Facturar", min_value=1.0, value=1.0)

                add_item = st.form_submit_button("Agregar al DTE")

                if add_item and prod_seleccionado:
                    sku_code = prod_seleccionado.split(" - ")[0]
                    row_prod = st.session_state.inventario_db[st.session_state.inventario_db["SKU"] == sku_code].iloc[0]

                    stock_actual = row_prod["Stock"]
                    precio_v = row_prod[tipo_precio_sel]
                    desc_prod = f"{row_prod['Descripción']} ({tipo_precio_sel.split()[0]})"

                    if cant > stock_actual:
                        st.error(f"Stock insuficiente. Disponible: {stock_actual}")
                    else:
                        subtotal = cant * precio_v
                        nuevo_row = pd.DataFrame(
                            [[sku_code, cant, desc_prod, precio_v, subtotal]],
                            columns=["SKU", "Cantidad", "Descripción", "Precio Unitario", "Ventas Gravadas"],
                        )
                        st.session_state.items_dte = pd.concat([st.session_state.items_dte, nuevo_row], ignore_index=True)
                        st.rerun()

        if not st.session_state.items_dte.empty:
            st.markdown("#### Detalle del Documento")
            st.dataframe(st.session_state.items_dte, use_container_width=True)

            total_gravado = float(st.session_state.items_dte["Ventas Gravadas"].sum())
            iva = round(total_gravado * 0.13, 2) if "CCF" in tipo_dte else 0.0
            total_pagar = round(total_gravado + iva, 2) if "CCF" in tipo_dte else round(total_gravado, 2)

            st.markdown(f"**Subtotal Gravado:** ${total_gravado:,.2f}")
            if "CCF" in tipo_dte:
                st.markdown(f"**IVA (13%):** ${iva:,.2f}")
            st.markdown(f"### **Total a Pagar: ${total_pagar:,.2f}**")

            conector_mh = HaciendaDTEConnector(
                ambiente=config_actual.get("ambiente_mh", "pruebas"),
                endpoint_url=config_actual.get("url_api_mh", ""),
                token=config_actual.get("token_mh", ""),
            )
            payload_preview = conector_mh.construir_payload_dte(
                tipo_dte=tipo_dte,
                emisor=config_actual,
                receptor={"nombre": cliente_nombre or "Consumidor Final", "nit_nrc": cliente_nit},
                fecha=fecha_emision,
                items_df=st.session_state.items_dte,
                total_gravado=total_gravado,
                iva=iva,
                total_pagar=total_pagar,
            )

            col_acciones_dte1, col_acciones_dte2, col_acciones_dte3 = st.columns(3)

            with col_acciones_dte1:
                if st.button("Transmitir DTE y Descargar Inventario"):
                    costo_total_venta = 0.0
                    for _, item in st.session_state.items_dte.iterrows():
                        sku_i = item["SKU"]
                        cant_i = float(item["Cantidad"])
                        matches = st.session_state.inventario_db[st.session_state.inventario_db["SKU"] == sku_i]
                        if not matches.empty:
                            idx = matches.index[0]
                            costo_u = float(st.session_state.inventario_db.loc[idx, "Costo ($)"])
                            costo_total_venta += cant_i * costo_u
                            st.session_state.inventario_db.loc[idx, "Stock"] -= cant_i

                    resp_api = conector_mh.enviar_dte_futuro(payload_preview)

                    # Enviar movimiento a Contabilidad
                    cuenta_cobro_cod = "1101" if condicion_operacion == "Contado" else "1105"
                    cuenta_cobro_nom = "Efectivo y Equivalentes / Caja General" if condicion_operacion == "Contado" else "Cuentas por Cobrar Clientes"
                    lineas_contables = [
                        (cuenta_cobro_cod, cuenta_cobro_nom, total_pagar, 0.0),
                        ("4101", "Ventas Gravadas", 0.0, total_gravado),
                    ]
                    if iva > 0:
                        lineas_contables.append(("2105", "Débito Fiscal IVA por Pagar", 0.0, iva))
                    if costo_total_venta > 0:
                        lineas_contables.append(("5101", "Costo de Ventas", costo_total_venta, 0.0))
                        lineas_contables.append(("1110", "Inventarios de Mercadería", 0.0, costo_total_venta))

                    ptd_id = registrar_partida_contable(
                        fecha_op=fecha_emision,
                        concepto=f"{tipo_dte} - {cliente_nombre or 'Consumidor Final'} ({resp_api['sello_recepcion']})",
                        lineas=lineas_contables,
                        mayorizar=True,
                    )

                    nuevo_hist = pd.DataFrame([{
                        "Fecha": str(fecha_emision),
                        "Tipo DTE": tipo_dte,
                        "Receptor": cliente_nombre or "Consumidor Final",
                        "NIT/NRC": cliente_nit or "N/A",
                        "Condición": condicion_operacion,
                        "Gravado ($)": round(total_gravado, 2),
                        "IVA ($)": round(iva, 2),
                        "Total ($)": round(total_pagar, 2),
                        "Estado API MH": f"{resp_api['estado']} ({ptd_id})",
                    }])
                    st.session_state.historial_dte = pd.concat([st.session_state.historial_dte, nuevo_hist], ignore_index=True)
                    st.session_state.items_dte = pd.DataFrame(columns=["SKU", "Cantidad", "Descripción", "Precio Unitario", "Ventas Gravadas"])
                    st.success(f"¡Documento registrado, stock descontado y partida {ptd_id} enviada a Contabilidad!")
                    st.balloons()
                    st.rerun()

            with col_acciones_dte2:
                if st.button("🖨️ Imprimir Factura / CCF / Ticket"):
                    doc_titulo = "COMPROBANTE DE CRÉDITO FISCAL (CCF)" if "CCF" in tipo_dte else tipo_dte.upper()
                    ticket_html = f"""
                    <div style="width: 340px; font-family: monospace; font-size: 11px; padding: 10px; border: 1px dashed #333;">
                        <h3 style="text-align: center; margin: 0;">{config_actual.get('nombre_comercial', 'EMPRESA')}</h3>
                        <p style="text-align: center; margin: 0;">{config_actual.get('razon_social', '')}</p>
                        <p style="text-align: center; margin: 0;">NIT: {config_actual.get('nit', '')} | NRC: {config_actual.get('nrc', '')}</p>
                        <p style="text-align: center; margin: 0;">{config_actual.get('direccion', '')}</p>
                        <p style="text-align: center; margin: 0;">Tel: {config_actual.get('telefono', '')} | Web: {config_actual.get('web', '')}</p>
                        <hr>
                        <p style="text-align: center; margin: 0; font-weight: bold;">{doc_titulo}</p>
                        <p><b>Cliente:</b> {cliente_nombre or 'Consumidor Final'}</p>
                        <p><b>NIT/NRC:</b> {cliente_nit or 'N/A'} | <b>Condición:</b> {condicion_operacion}</p>
                        <p><b>Fecha:</b> {fecha_emision}</p>
                        <hr>
                    """
                    for _, row in st.session_state.items_dte.iterrows():
                        ticket_html += f"<div>{row['Cantidad']}x {row['Descripción']} - ${row['Ventas Gravadas']:,.2f}</div>"
                    ticket_html += f"""
                        <hr>
                        <div><b>Subtotal Gravado:</b> ${total_gravado:,.2f}</div>
                        {"<div><b>IVA (13%):</b> $" + f"{iva:,.2f}</div>" if "CCF" in tipo_dte else ""}
                        <h4 style="text-align: right; margin: 4px 0 0 0;">TOTAL: ${total_pagar:,.2f}</h4>
                        <p style="text-align: center; margin-top: 10px; font-size: 9px;">Preparado para DTE / API MH - RI ERP Cloud</p>
                    </div>
                    <script>window.print();</script>
                    """
                    st.components.v1.html(ticket_html, height=480)

            with col_acciones_dte3:
                st.download_button(
                    label="⬇️ Descargar Payload DTE (JSON)",
                    data=json.dumps(payload_preview, indent=2, ensure_ascii=False).encode("utf-8"),
                    file_name=f"payload_dte_{fecha_emision}.json",
                    mime="application/json",
                )

    with tab2:
        st.markdown("### Historial de Documentos Emitidos")
        if st.session_state.historial_dte.empty:
            st.info("Aún no se han emitido documentos en esta sesión.")
        else:
            st.dataframe(st.session_state.historial_dte, use_container_width=True)
            st.download_button(
                label="⬇️ Descargar Historial DTE (Excel)",
                data=generar_excel_bytes({"Historial_DTE": st.session_state.historial_dte}),
                file_name=f"historial_dte_{datetime.now().strftime('%Y%m%d')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )

    with tab3:
        st.markdown("### ⚙️ Configuración del Perfil de Empresa, Datos del Emisor y Futura API MH")
        with st.form("form_config_empresa"):
            c_e1, c_e2 = st.columns(2)
            rs = c_e1.text_input("Razón Social", value=config_actual.get("razon_social", ""))
            nc = c_e2.text_input("Nombre Comercial", value=config_actual.get("nombre_comercial", ""))

            c_e3, c_e4 = st.columns(2)
            nit_emp = c_e3.text_input("NIT de la Empresa", value=config_actual.get("nit", ""))
            nrc_emp = c_e4.text_input("NRC (Número de Registro)", value=config_actual.get("nrc", ""))

            giro_emp = st.text_input("Giro / Actividad Económica", value=config_actual.get("giro", ""))
            dir_emp = st.text_input("Dirección Fiscal", value=config_actual.get("direccion", ""))

            c_e5, c_e6, c_e7 = st.columns(3)
            tel_emp = c_e5.text_input("Teléfono de Contacto", value=config_actual.get("telefono", ""))
            mail_emp = c_e6.text_input("Correo Electrónico", value=config_actual.get("correo", ""))
            web_emp = c_e7.text_input("Sitio Web", value=config_actual.get("web", ""))

            c_api1, c_api2 = st.columns(2)
            amb_mh = c_api1.selectbox(
                "Ambiente Futuro API Ministerio de Hacienda",
                ["pruebas", "produccion"],
                index=0 if config_actual.get("ambiente_mh", "pruebas") == "pruebas" else 1,
            )
            url_api_mh = c_api2.text_input("URL Endpoint API MH (Futura conexión)", value=config_actual.get("url_api_mh", ""))

            token_mh = st.text_input("Token / API Key de Transmisión Ministerio de Hacienda", type="password", value=config_actual.get("token_mh", ""))

            guardar_conf = st.form_submit_button("Guardar Configuración de Empresa", type="primary")
            if guardar_conf:
                st.session_state.empresas_config[st.session_state.username] = {
                    "razon_social": rs,
                    "nombre_comercial": nc,
                    "nit": nit_emp,
                    "nrc": nrc_emp,
                    "giro": giro_emp,
                    "direccion": dir_emp,
                    "telefono": tel_emp,
                    "correo": mail_emp,
                    "web": web_emp,
                    "token_mh": token_mh,
                    "ambiente_mh": amb_mh,
                    "url_api_mh": url_api_mh,
                }
                st.success("¡Datos de la empresa actualizados correctamente!")
                st.rerun()


def render_caja():
    st.subheader("💵 Control de Caja, Aperturas, Cierres y Cambios de Turno")

    tab_ca1, tab_ca2 = st.tabs(["Control de Caja Actual", "Historial / Arqueos y Cortes Diarios"])

    with tab_ca1:
        estado_caja = st.session_state.caja_sesion

        if not estado_caja["abierta"]:
            st.warning("⚠️ La caja se encuentra CERRADA en este momento.")
            with st.form("form_abrir_caja"):
                st.markdown("### Apertura de Caja / Turno")
                fondo = st.number_input("Fondo Inicial en Efectivo ($)", min_value=0.0, value=50.0)
                turno = st.selectbox("Seleccionar Turno", ["Turno 1 (Mañana)", "Turno 2 (Tarde)", "Turno 3 (Noche / Especial)"])
                responsable = st.text_input("Cajero / Responsable del Turno", value=st.session_state.username)

                abrir_btn = st.form_submit_button("Abrir Caja", type="primary")
                if abrir_btn:
                    st.session_state.caja_sesion = {
                        "abierta": True,
                        "fondo_inicial": fondo,
                        "turno": turno,
                        "responsable": responsable,
                    }
                    st.success(f"¡Caja abierta exitosamente para el {turno}!")
                    st.rerun()
        else:
            st.success(f"🟢 Caja Abierta | Turno: {estado_caja['turno']} | Responsable: {estado_caja['responsable']}")
            st.metric("Fondo Inicial Registrado", f"${estado_caja['fondo_inicial']:,.2f}")

            st.markdown("---")
            with st.form("form_cerrar_caja"):
                st.markdown("### Cierre de Turno / Corte Diario y Envío a Contabilidad")
                fecha_corte = st.date_input("Fecha del Corte de Caja", datetime.now())
                efectivo_contado = st.number_input("Efectivo Físico Contado en Caja ($)", min_value=0.0, value=50.0)
                observaciones = st.text_area("Observaciones del Turno / Cambios")

                cerrar_btn = st.form_submit_button("Realizar Corte de Caja, Enviar a Contabilidad y Cerrar Turno")
                if cerrar_btn:
                    fondo_ini = float(estado_caja["fondo_inicial"])
                    diferencia = round(float(efectivo_contado) - fondo_ini, 2)
                    ahora_str = f"{fecha_corte} {datetime.now().strftime('%H:%M:%S')}"

                    # Enviar corte de caja a contabilidad
                    lineas_caja = []
                    if diferencia > 0:
                        lineas_caja.append(("1101", "Efectivo y Equivalentes / Caja General", diferencia, 0.0))
                        lineas_caja.append(("4101", "Ventas Gravadas", 0.0, diferencia))
                    elif diferencia < 0:
                        faltante = abs(diferencia)
                        lineas_caja.append(("6101", "Gastos de Operación y Administración", faltante, 0.0))
                        lineas_caja.append(("1101", "Efectivo y Equivalentes / Caja General", 0.0, faltante))

                    ptd_msg = ""
                    if lineas_caja:
                        ptd = registrar_partida_contable(
                            fecha_op=fecha_corte,
                            concepto=f"Corte de Caja ({estado_caja['turno']}) - Resp.: {estado_caja['responsable']}",
                            lineas=lineas_caja,
                            mayorizar=True,
                        )
                        ptd_msg = f" Partida {ptd} enviada a Contabilidad."

                    nuevo_corte = pd.DataFrame([{
                        "Fecha/Hora": ahora_str,
                        "Turno": estado_caja["turno"],
                        "Responsable": estado_caja["responsable"],
                        "Fondo Inicial ($)": round(fondo_ini, 2),
                        "Efectivo Contado ($)": round(float(efectivo_contado), 2),
                        "Diferencia ($)": diferencia,
                        "Observaciones": observaciones or "Corte diario registrado",
                    }])
                    st.session_state.cortes_caja_historial = pd.concat(
                        [st.session_state.cortes_caja_historial, nuevo_corte], ignore_index=True
                    )
                    st.session_state.caja_sesion["abierta"] = False
                    st.success(f"¡Corte de caja registrado y caja cerrada!{ptd_msg}")
                    st.rerun()

    with tab_ca2:
        st.markdown("### Reportes Diarios de Cortes de Caja e Impresión / Descarga PDF")
        cortes_df = st.session_state.cortes_caja_historial
        if cortes_df.empty:
            st.info("Aún no se han registrado cortes de caja en esta sesión.")
        else:
            st.dataframe(cortes_df, use_container_width=True)

            lineas_pdf_caja = []
            for _, r in cortes_df.iterrows():
                lineas_pdf_caja.append(
                    f"{r['Fecha/Hora']} | {r['Turno']} | {r['Responsable']} | "
                    f"Fondo: ${r['Fondo Inicial ($)']:.2f} | Contado: ${r['Efectivo Contado ($)']:.2f} | Dif: ${r['Diferencia ($)']:.2f}"
                )

            c_pdf, c_imp = st.columns(2)
            with c_pdf:
                st.download_button(
                    label="⬇️ Descargar Reporte Diario de Cortes (PDF)",
                    data=generar_pdf_bytes(
                        titulo="REPORTE DIARIO DE CORTES DE CAJA",
                        subtitulo=f"Emitido: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
                        lineas=lineas_pdf_caja,
                    ),
                    file_name=f"cortes_caja_{datetime.now().strftime('%Y%m%d')}.pdf",
                    mime="application/pdf",
                )
            with c_imp:
                render_bloque_impresion_html(
                    titulo="Vista Imprimible - Cortes de Caja",
                    subtitulo="Use el botón para imprimir el reporte diario",
                    filas_texto=lineas_pdf_caja,
                    altura=260,
                )


def render_inventarios():
    st.subheader("📦 Módulo de Inventarios (Marroquinería y Accesorios)")

    columnas_requeridas = ["SKU", "Descripción", "Stock", "Costo ($)", "Precio Unidad ($)", "Precio Mayoreo ($)", "Precio Especial ($)"]
    for col in columnas_requeridas:
        if col not in st.session_state.inventario_db.columns:
            st.session_state.inventario_db[col] = 0.0 if "($)" in col or col == "Stock" else ""

    tab_i0, tab_i1, tab_i2, tab_i3 = st.tabs([
        "📥 Carga Masiva Inicial",
        "Control de Stock y Precios",
        "Registro de Compras (Entradas)",
        "📊 Reportes y Respaldo Contable",
    ])

    with tab_i0:
        st.markdown("### Importación Masiva de Inventario (Excel / CSV)")
        archivo_carga = st.file_uploader("Selecciona archivo de inventario inicial", type=["csv", "xlsx"])
        if archivo_carga:
            try:
                df_upload = pd.read_csv(archivo_carga) if archivo_carga.name.endswith(".csv") else pd.read_excel(archivo_carga)
                st.dataframe(df_upload.head(), use_container_width=True)
                if st.button("Confirmar e Importar al Inventario General", type="primary"):
                    for col in columnas_requeridas:
                        if col not in df_upload.columns and col != "SKU":
                            df_upload[col] = 0.0
                    st.session_state.inventario_db = pd.concat([st.session_state.inventario_db, df_upload[columnas_requeridas]], ignore_index=True)
                    st.success("¡Inventario cargado masivamente con éxito!")
                    st.rerun()
            except Exception as e:
                st.error(f"Error al procesar el archivo: {e}")

    with tab_i1:
        st.markdown("### Maestro de Artículos y Precios Múltiples")
        df_inv = st.session_state.inventario_db.copy()
        df_inv["Valor Stock Costo ($)"] = (df_inv["Stock"] * df_inv["Costo ($)"]).round(2)
        df_inv["Margen Unidad ($)"] = df_inv["Precio Unidad ($)"] - df_inv["Costo ($)"]
        df_inv["Margen (%)"] = ((df_inv["Margen Unidad ($)"] / df_inv["Precio Unidad ($)"]) * 100).fillna(0).round(2)
        st.dataframe(df_inv, use_container_width=True)

        st.markdown("---")
        st.markdown("#### Registro Individual o Producto No Clasificado (Libre)")
        with st.form("form_nuevo_prod_avanzado"):
            c1, c2, c3 = st.columns(3)
            sku = c1.text_input("SKU / Código de Barras", value=f"LILY-0{len(df_inv)+1}")

            tipo_prod_opcion = c2.selectbox(
                "Categoría / Estilo",
                [
                    "Cartera Artesanal de Cuero",
                    "Morral Casual",
                    "Bandolera Exec",
                    "Cartera Pistera",
                    "Cartera Estilo OH",
                    "Cartera Estilo CK",
                    "Sombrero de Sol / Moda",
                    "Gorras Casuales",
                    "Mochila Escolar / Urbana",
                    "Producto No Clasificado 1 (Libre)",
                    "Producto No Clasificado 2 (Libre)",
                    "Producto No Clasificado 3 (Libre)",
                ],
            )

            desc_libre = ""
            if "Libre" in tipo_prod_opcion:
                desc_libre = c3.text_input("Especifique Nombre del Producto Libre", value="Artículo Especial")
                desc_final = desc_libre
            else:
                desc_final = tipo_prod_opcion
                c3.markdown("")

            c4, c5, c6, c7, c8 = st.columns(5)
            stock_ini = c4.number_input("Stock Inicial", min_value=0.0, value=10.0)
            costo = c5.number_input("Costo Unitario ($)", min_value=0.0, value=5.0)
            precio_u = c6.number_input("Precio Unidad ($)", min_value=0.0, value=10.0)
            precio_m = c7.number_input("Precio Mayoreo ($)", min_value=0.0, value=8.50)
            precio_e = c8.number_input("Precio Especial ($)", min_value=0.0, value=7.50)

            guardar_prod = st.form_submit_button("Guardar Producto en Inventario")
            if guardar_prod and desc_final:
                nuevo = pd.DataFrame([{
                    "SKU": sku,
                    "Descripción": desc_final,
                    "Stock": stock_ini,
                    "Costo ($)": costo,
                    "Precio Unidad ($)": precio_u,
                    "Precio Mayoreo ($)": precio_m,
                    "Precio Especial ($)": precio_e,
                }])
                st.session_state.inventario_db = pd.concat([st.session_state.inventario_db, nuevo], ignore_index=True)
                st.success("¡Artículo registrado con éxito!")
                st.rerun()

    with tab_i2:
        st.markdown("### Registro de Entradas por Compras a Proveedores")
        if not st.session_state.inventario_db.empty:
            with st.form("form_compra_inv_seguro"):
                sku_compra = st.selectbox("Seleccionar Producto", options=st.session_state.inventario_db["SKU"] + " - " + st.session_state.inventario_db["Descripción"])
                cant_compra = st.number_input("Cantidad Comprada", min_value=1.0, value=10.0)
                nuevo_costo = st.number_input("Nuevo Costo Unitario de Compra ($)", min_value=0.0, value=5.0)
                enviar_conta_compra = st.checkbox("Generar partida contable automática en Contabilidad", value=True)

                procesar_compra = st.form_submit_button("Registrar Entrada al Inventario")
                if procesar_compra:
                    sku_code = sku_compra.split(" - ")[0]
                    idx = st.session_state.inventario_db[st.session_state.inventario_db["SKU"] == sku_code].index[0]
                    desc_item = st.session_state.inventario_db.loc[idx, "Descripción"]
                    st.session_state.inventario_db.loc[idx, "Stock"] += cant_compra
                    st.session_state.inventario_db.loc[idx, "Costo ($)"] = nuevo_costo

                    msg_extra = ""
                    if enviar_conta_compra:
                        monto_compra = round(float(cant_compra) * float(nuevo_costo), 2)
                        ptd = registrar_partida_contable(
                            fecha_op=datetime.now().date(),
                            concepto=f"Compra Inventario {sku_code} - {desc_item} ({cant_compra} u.)",
                            lineas=[
                                ("1110", "Inventarios de Mercadería", monto_compra, 0.0),
                                ("2101", "Cuentas por Pagar Proveedores", 0.0, monto_compra),
                            ],
                            mayorizar=True,
                        )
                        msg_extra = f" Partida {ptd} registrada en Contabilidad."
                    st.success(f"¡Entrada registrada con éxito!{msg_extra}")
                    st.rerun()

    with tab_i3:
        st.markdown("### Reportes de Inventario (PDF / Excel) y Respaldo Contable")
        df_rep = st.session_state.inventario_db.copy()
        df_rep["Valor Total Costo ($)"] = (df_rep["Stock"] * df_rep["Costo ($)"]).round(2)
        df_rep["Valor Total Venta Unidad ($)"] = (df_rep["Stock"] * df_rep["Precio Unidad ($)"]).round(2)

        total_inv_fisico_costo = float(df_rep["Valor Total Costo ($)"].sum())

        # Calcular saldo contable de cuenta 1110 (Inventarios de Mercadería)
        mayor_df, _, _, _, _, _ = calcular_mayor_y_estados()
        fila_1110 = mayor_df[mayor_df["Código"] == "1110"]
        saldo_contable_inv = float(fila_1110["Saldo ($)"].iloc[0]) if not fila_1110.empty else 0.0
        diferencia_respaldo = round(total_inv_fisico_costo - saldo_contable_inv, 2)

        m1, m2, m3 = st.columns(3)
        m1.metric("Valuación Inventario (Costo)", f"${total_inv_fisico_costo:,.2f}")
        m2.metric("Saldo Contable Cta. 1110", f"${saldo_contable_inv:,.2f}")
        m3.metric("Diferencia Respaldo vs. Contabilidad", f"${diferencia_respaldo:,.2f}")

        if abs(diferencia_respaldo) < 0.01:
            st.success("El inventario reportado respalda el saldo contable registrado en la cuenta 1110.")
        else:
            st.warning(
                f"Existe una diferencia de ${diferencia_respaldo:,.2f} entre el valor de inventario (${total_inv_fisico_costo:,.2f}) "
                f"y el saldo contable mayorizado en Cta. 1110 (${saldo_contable_inv:,.2f}). Revise partidas de apertura, compras o ventas."
            )

        st.dataframe(df_rep, use_container_width=True)

        lineas_pdf_inv = [
            f"{r['SKU']} | {r['Descripción']} | Stock: {r['Stock']} | Costo: ${r['Costo ($)']:.2f} | Total Costo: ${r['Valor Total Costo ($)']:.2f}"
            for _, r in df_rep.iterrows()
        ]
        lineas_pdf_inv.append(f"TOTAL INVENTARIO COSTO: ${total_inv_fisico_costo:,.2f} | SALDO CONTABLE 1110: ${saldo_contable_inv:,.2f} | DIF: ${diferencia_respaldo:,.2f}")

        c_e, c_p, c_i = st.columns(3)
        with c_e:
            st.download_button(
                label="⬇️ Descargar Inventario (Excel)",
                data=generar_excel_bytes({"Inventario": df_rep}),
                file_name=f"reporte_inventario_{datetime.now().strftime('%Y%m%d')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        with c_p:
            st.download_button(
                label="⬇️ Descargar Inventario (PDF)",
                data=generar_pdf_bytes(
                    titulo="REPORTE DE INVENTARIO Y RESPALDO CONTABLE",
                    subtitulo=f"Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
                    lineas=lineas_pdf_inv,
                ),
                file_name=f"reporte_inventario_{datetime.now().strftime('%Y%m%d')}.pdf",
                mime="application/pdf",
            )
        with c_i:
            if st.button("🖨️ Vista Imprimible Inventario"):
                render_bloque_impresion_html(
                    titulo="Reporte de Inventario y Respaldo Contable",
                    subtitulo=f"Fecha de corte: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
                    df_tabla=df_rep,
                    resumen_cards=[
                        ("Valuación Costo", f"${total_inv_fisico_costo:,.2f}"),
                        ("Saldo Contable (1110)", f"${saldo_contable_inv:,.2f}"),
                        ("Diferencia", f"${diferencia_respaldo:,.2f}"),
                    ],
                    altura=380,
                )


def render_contabilidad():
    st.subheader("📊 Módulo de Contabilidad, Mayorización, Cierre y Estados Financieros")
    tab_c1, tab_c2, tab_c3, tab_c4, tab_c5 = st.tabs([
        "Registro y Partidas",
        "Libro Diario y Mayorización",
        "Catálogo (Base Business Central)",
        "Cierre Contable",
        "Balance General y Resultados",
    ])

    with tab_c1:
        st.markdown("### Nueva Partida Contable")
        fecha_partida = st.date_input("Fecha de Operación", datetime.now(), key="fecha_p")
        concepto = st.text_input("Concepto General de la Partida")

        with st.form("form_asiento"):
            col_c1, col_c2, col_c3, col_c4 = st.columns([1, 2, 1, 1])
            cod_cuenta = col_c1.text_input("Código", value="1101")
            nom_cuenta = col_c2.text_input("Nombre de Cuenta")
            debe = col_c3.number_input("Debe ($)", min_value=0.0, value=0.0)
            haber = col_c4.number_input("Haber ($)", min_value=0.0, value=0.0)

            add_linea = st.form_submit_button("Agregar Línea al Asiento")
            if add_linea and nom_cuenta:
                num_partida = (
                    len(st.session_state.libro_diario["Partida"].unique()) + 1
                    if not st.session_state.libro_diario.empty and "Partida" in st.session_state.libro_diario.columns
                    else 1
                )
                nueva_linea = pd.DataFrame(
                    [[f"PTD-{fecha_partida.strftime('%Y%m%d')}-{num_partida:03d}", str(fecha_partida), cod_cuenta, nom_cuenta, debe, haber, concepto, "No"]],
                    columns=["Partida", "Fecha", "Código", "Cuenta", "Debe", "Haber", "Concepto", "Mayorizada"],
                )
                st.session_state.libro_diario = pd.concat([st.session_state.libro_diario, nueva_linea], ignore_index=True)
                st.rerun()

        if not st.session_state.libro_diario.empty:
            st.dataframe(st.session_state.libro_diario, use_container_width=True)
            total_debe = float(st.session_state.libro_diario["Debe"].sum())
            total_haber = float(st.session_state.libro_diario["Haber"].sum())

            col_t1, col_t2, col_t3 = st.columns(3)
            col_t1.metric("Total Debe", f"${total_debe:,.2f}")
            col_t2.metric("Total Haber", f"${total_haber:,.2f}")

            diferencia = abs(total_debe - total_haber)
            if diferencia < 0.01:
                col_t3.metric("Estado", "Cuadrada ✅")
                c_may, c_imp_p = st.columns(2)
                with c_may:
                    if st.button("Guardar y Mayorizar Partida"):
                        st.session_state.libro_diario["Mayorizada"] = "Sí"
                        st.success("¡Partida registrada y mayorizada con éxito!")
                        st.rerun()
                with c_imp_p:
                    lineas_partida = [
                        f"{r['Partida']} | {r['Fecha']} | {r['Código']} {r['Cuenta']} | Debe: ${r['Debe']:.2f} | Haber: ${r['Haber']:.2f} | {r['Concepto']}"
                        for _, r in st.session_state.libro_diario.iterrows()
                    ]
                    st.download_button(
                        label="⬇️ Descargar Partidas (PDF)",
                        data=generar_pdf_bytes(
                            titulo="PARTIDAS CONTABLES",
                            subtitulo=f"Concepto: {concepto or 'General'} | Fecha: {fecha_partida}",
                            lineas=lineas_partida,
                        ),
                        file_name=f"partidas_{fecha_partida}.pdf",
                        mime="application/pdf",
                    )
            else:
                col_t3.metric("Estado", "Descuadrada ❌", delta=f"-${diferencia:,.2f}")
                st.warning("Debe y Haber deben coincidir.")

    with tab_c2:
        st.markdown("### Libro Diario General y Mayorización")
        if st.session_state.libro_diario.empty:
            st.info("No hay movimientos registrados en el Libro Diario.")
        else:
            st.dataframe(st.session_state.libro_diario, use_container_width=True)

            if st.button("🔄 Mayorizar Todas las Partidas del Diario"):
                st.session_state.libro_diario["Mayorizada"] = "Sí"
                st.success("Todas las partidas han sido mayorizadas.")
                st.rerun()

            mayor_df, _, _, _, _, _ = calcular_mayor_y_estados()
            st.markdown("#### Mayorización por Cuenta")
            st.dataframe(mayor_df, use_container_width=True)

            lineas_mayor = [
                f"{r['Código']} - {r['Cuenta']} | Debe: ${r['Debe Acumulado ($)']:.2f} | Haber: ${r['Haber Acumulado ($)']:.2f} | Saldo: ${r['Saldo ($)']:.2f}"
                for _, r in mayor_df.iterrows()
            ]
            c_m1, c_m2, c_m3 = st.columns(3)
            with c_m1:
                st.download_button(
                    label="⬇️ Descargar Diario y Mayor (Excel)",
                    data=generar_excel_bytes({"Libro_Diario": st.session_state.libro_diario, "Libro_Mayor": mayor_df}),
                    file_name=f"mayorizacion_{datetime.now().strftime('%Y%m%d')}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            with c_m2:
                st.download_button(
                    label="⬇️ Descargar Mayorización (PDF)",
                    data=generar_pdf_bytes(
                        titulo="REPORTE DE MAYORIZACIÓN CONTABLE",
                        subtitulo=f"Generado: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
                        lineas=lineas_mayor,
                    ),
                    file_name=f"mayorizacion_{datetime.now().strftime('%Y%m%d')}.pdf",
                    mime="application/pdf",
                )
            with c_m3:
                render_bloque_impresion_html(
                    titulo="Impresión de Mayorización",
                    subtitulo="Saldos acumulados por cuenta",
                    filas_texto=lineas_mayor,
                    altura=240,
                )

    with tab_c3:
        st.markdown("### Catálogo de Cuentas (Base Reportes Financieros Business Central)")
        cat_df = st.session_state.catalogo_cuentas
        st.dataframe(cat_df, use_container_width=True)

        with st.form("form_agregar_cuenta_bc"):
            st.markdown("#### Agregar Cuenta al Catálogo")
            cc1, cc2, cc3, cc4 = st.columns(4)
            n_cod = cc1.text_input("Código Cuenta", value="1120")
            n_nom = cc2.text_input("Nombre de Cuenta", value="Bancos Cuenta Corriente")
            n_cat = cc3.selectbox("Categoría BC", ["Activo", "Pasivo", "Patrimonio", "Ingresos", "Costos", "Gastos"])
            n_tipo = cc4.selectbox("Tipo Cuenta", ["Registro", "Encabezado", "Total"])
            n_grp = st.text_input("Grupo de Reporte Financiero", value="Activo Corriente")
            if st.form_submit_button("Agregar Cuenta"):
                if n_cod and n_nom:
                    nat = "Acreedora" if n_cat in ["Pasivo", "Patrimonio", "Ingresos"] else "Deudora"
                    nueva_c = pd.DataFrame([{
                        "Código": n_cod,
                        "Cuenta": n_nom,
                        "Categoría BC": n_cat,
                        "Tipo Cuenta": n_tipo,
                        "Grupo Reporte": n_grp,
                        "Naturaleza": nat,
                    }])
                    st.session_state.catalogo_cuentas = pd.concat([cat_df, nueva_c], ignore_index=True)
                    st.success("Cuenta agregada al catálogo.")
                    st.rerun()

        lineas_cat = [
            f"{r['Código']} | {r['Cuenta']} | Cat: {r['Categoría BC']} | Tipo: {r['Tipo Cuenta']} | Grupo: {r['Grupo Reporte']}"
            for _, r in cat_df.iterrows()
        ]
        col_cat1, col_cat2 = st.columns(2)
        with col_cat1:
            st.download_button(
                label="⬇️ Descargar Catálogo (Excel)",
                data=generar_excel_bytes({"Catalogo_Cuentas": cat_df}),
                file_name="catalogo_cuentas_bc.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        with col_cat2:
            st.download_button(
                label="⬇️ Descargar Catálogo (PDF)",
                data=generar_pdf_bytes(
                    titulo="CATÁLOGO DE CUENTAS - BASE BUSINESS CENTRAL",
                    subtitulo=f"Emitido: {datetime.now().strftime('%Y-%m-%d')}",
                    lineas=lineas_cat,
                ),
                file_name="catalogo_cuentas_bc.pdf",
                mime="application/pdf",
            )

    with tab_c4:
        st.markdown("### Proceso de Cierre Contable")
        mayor_df, _, _, _, total_ing, util_neta = calcular_mayor_y_estados()
        total_costos_gastos = round(total_ing - util_neta, 2)

        c1, c2, c3 = st.columns(3)
        c1.metric("Ingresos Acumulados", f"${total_ing:,.2f}")
        c2.metric("Costos y Gastos Acumulados", f"${total_costos_gastos:,.2f}")
        c3.metric("Utilidad / Pérdida del Período", f"${util_neta:,.2f}")

        fecha_cierre = st.date_input("Fecha de Cierre Contable", datetime.now(), key="fecha_cierre_inp")
        periodo_cierre = st.text_input("Descripción del Período", value=datetime.now().strftime("%Y-%m"))

        if st.button("Ejecutar Cierre Contable del Período", type="primary"):
            # Registrar asiento de cierre de cuentas de resultado hacia utilidad/pérdida del ejercicio
            lineas_cierre = []
            if total_ing > 0:
                lineas_cierre.append(("4101", "Ventas Gravadas", total_ing, 0.0))
                lineas_cierre.append(("3105", "Utilidades / Pérdidas Acumuladas y del Ejercicio", 0.0, total_ing))
            if total_costos_gastos > 0:
                lineas_cierre.append(("3105", "Utilidades / Pérdidas Acumuladas y del Ejercicio", total_costos_gastos, 0.0))
                lineas_cierre.append(("5101", "Costo de Ventas", 0.0, total_costos_gastos))

            if lineas_cierre:
                registrar_partida_contable(
                    fecha_op=fecha_cierre,
                    concepto=f"Cierre Contable Período {periodo_cierre}",
                    lineas=lineas_cierre,
                    mayorizar=True,
                )

            nuevo_cierre = pd.DataFrame([{
                "Fecha Cierre": str(fecha_cierre),
                "Periodo": periodo_cierre,
                "Ingresos ($)": round(total_ing, 2),
                "Costos y Gastos ($)": round(total_costos_gastos, 2),
                "Utilidad/Perdida ($)": round(util_neta, 2),
                "Estado": "Cerrado",
            }])
            st.session_state.cierres_contables = pd.concat([st.session_state.cierres_contables, nuevo_cierre], ignore_index=True)
            st.success(f"Cierre contable del período {periodo_cierre} ejecutado.")
            st.rerun()

        if not st.session_state.cierres_contables.empty:
            st.markdown("#### Historial de Cierres Contables")
            st.dataframe(st.session_state.cierres_contables, use_container_width=True)

    with tab_c5:
        st.markdown("### Balance General y Estado de Resultados")
        mayor_df, t_activo, t_pasivo, t_patrimonio, t_ingresos, util_neta = calcular_mayor_y_estados()

        col_bg, col_er = st.columns(2)

        with col_bg:
            st.markdown("#### Balance General")
            df_bg = mayor_df[mayor_df["Categoría BC"].isin(["Activo", "Pasivo", "Patrimonio"]) & (mayor_df["Tipo Cuenta"] == "Registro")]
            st.dataframe(df_bg[["Código", "Cuenta", "Categoría BC", "Saldo ($)"]], use_container_width=True)
            st.markdown(f"**Total Activo:** ${t_activo:,.2f}")
            st.markdown(f"**Total Pasivo:** ${t_pasivo:,.2f}")
            st.markdown(f"**Total Patrimonio (incl. Resultado):** ${t_patrimonio:,.2f}")
            st.markdown(f"**Pasivo + Patrimonio:** ${(t_pasivo + t_patrimonio):,.2f}")

        with col_er:
            st.markdown("#### Estado de Resultados")
            df_er = mayor_df[mayor_df["Categoría BC"].isin(["Ingresos", "Costos", "Gastos"]) & (mayor_df["Tipo Cuenta"] == "Registro")]
            st.dataframe(df_er[["Código", "Cuenta", "Categoría BC", "Saldo ($)"]], use_container_width=True)
            st.markdown(f"**Total Ingresos:** ${t_ingresos:,.2f}")
            st.markdown(f"**Total Costos y Gastos:** ${(t_ingresos - util_neta):,.2f}")
            st.markdown(f"### **Resultado Neto del Ejercicio: ${util_neta:,.2f}**")

        lineas_ef = [
            "=== BALANCE GENERAL ===",
            f"Total Activo: ${t_activo:,.2f}",
            f"Total Pasivo: ${t_pasivo:,.2f}",
            f"Total Patrimonio (incl. Resultado): ${t_patrimonio:,.2f}",
            "=== ESTADO DE RESULTADOS ===",
            f"Ingresos: ${t_ingresos:,.2f}",
            f"Costos y Gastos: ${(t_ingresos - util_neta):,.2f}",
            f"Utilidad / Pérdida Neta: ${util_neta:,.2f}",
        ]

        ef_c1, ef_c2, ef_c3 = st.columns(3)
        with ef_c1:
            st.download_button(
                label="⬇️ Descargar Estados Financieros (Excel)",
                data=generar_excel_bytes({
                    "Balance_General": df_bg,
                    "Estado_Resultados": df_er,
                    "Mayor_General": mayor_df,
                }),
                file_name=f"estados_financieros_{datetime.now().strftime('%Y%m%d')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        with ef_c2:
            st.download_button(
                label="⬇️ Descargar Estados Financieros (PDF)",
                data=generar_pdf_bytes(
                    titulo="BALANCE GENERAL Y ESTADO DE RESULTADOS",
                    subtitulo=f"Fecha de emisión: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
                    lineas=lineas_ef,
                ),
                file_name=f"estados_financieros_{datetime.now().strftime('%Y%m%d')}.pdf",
                mime="application/pdf",
            )
        with ef_c3:
            render_bloque_impresion_html(
                titulo="Impresión Estados Financieros",
                subtitulo="Resumen de Balance General y Estado de Resultados",
                filas_texto=lineas_ef,
                altura=240,
            )


def main_dashboard():
    st.sidebar.title("RI Consultores")
    st.sidebar.markdown(f"**Usuario:** {st.session_state.username}")
    st.sidebar.markdown("---")

    menu = st.sidebar.radio(
        "Navegación Principal",
        ["Inicio", "Contabilidad", "Facturación DTE", "Control de Caja", "Inventarios y Activo Fijo"],
    )

    if st.sidebar.button("Cerrar Sesión"):
        st.session_state.authenticated = False
        st.session_state.username = ""
        st.rerun()

    if menu == "Inicio":
        st.title("Panel de Control General")
        _, _, _, _, _, util_neta = calcular_mayor_y_estados()
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Artículos en Inventario", len(st.session_state.inventario_db))
        col2.metric("Caja Turno", "Abierta 🟢" if st.session_state.caja_sesion["abierta"] else "Cerrada 🔴")
        col3.metric("Resultado Contable", f"${util_neta:,.2f}")
        col4.metric("Estado del Sistema", "Óptimo 🚀")
    elif menu == "Contabilidad":
        render_contabilidad()
    elif menu == "Facturación DTE":
        render_facturacion()
    elif menu == "Control de Caja":
        render_caja()
    elif menu == "Inventarios y Activo Fijo":
        render_inventarios()


if not st.session_state.authenticated:
    login_screen()
else:
    main_dashboard()
