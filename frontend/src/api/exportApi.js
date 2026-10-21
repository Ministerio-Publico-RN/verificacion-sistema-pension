/**
 * Generador y exportador de reportes en el cliente respetando las columnas visibles
 */
import { splitRegimenPrevisional } from '../hooks/useWorkers';
import { jsPDF } from 'jspdf';
import autoTable from 'jspdf-autotable';

export function extractNames(w) {
  let apePat = w.ape_paterno || w.paterno || '';
  let apeMat = w.ape_materno || w.materno || '';
  let nombres = w.nombres || (w.primer_nombre ? `${w.primer_nombre || ''} ${w.segundo_nombre || ''}`.trim() : '');

  if (!apePat && !apeMat && (w.apellidos_nombres || w.nombre_completo)) {
    const full = (w.apellidos_nombres || w.nombre_completo).trim();
    if (full.includes(',')) {
      const [apels, noms] = full.split(',');
      const parts = apels.trim().split(/\s+/);
      apePat = parts[0] || '';
      apeMat = parts.slice(1).join(' ') || '';
      nombres = (noms || '').trim();
    } else {
      const parts = full.split(/\s+/);
      if (parts.length >= 3) {
        apePat = parts[0];
        apeMat = parts[1];
        nombres = parts.slice(2).join(' ');
      } else {
        apePat = parts[0] || '';
        nombres = parts.slice(1).join(' ') || '';
      }
    }
  }
  return { apePat, apeMat, nombres };
}

export function exportVisibleReport(format = 'xlsx', workers = [], visibleColumns = {}, mode = null) {
  if (!workers || workers.length === 0) {
    alert('No hay registros para exportar.');
    return;
  }

  const isSimple = mode === 'consulta_simple';

  let activeCols;
  if (isSimple) {
    // Formato específico para Consulta Simple con campos separados y datos oficiales SBS
    activeCols = [
      { key: 'dni', label: 'DNI', get: (w) => `"${w.dni || ''}"` },
      { key: 'nombres', label: 'NOMBRES', get: (w) => `"${extractNames(w).nombres}"` },
      { key: 'ape_paterno', label: 'APELLIDO PATERNO', get: (w) => `"${extractNames(w).apePat}"` },
      { key: 'ape_materno', label: 'APELLIDO MATERNO', get: (w) => `"${extractNames(w).apeMat}"` },
      { key: 'cuspp_sbs', label: 'CUSP (SBS)', get: (w) => `"${w.sbs_resultado?.cuspp || '-'}"` },
      { key: 'afp_sbs', label: 'AFP (SBS)', get: (w) => `"${w.sbs_resultado?.afp || (w.sbs_resultado ? 'NO REGISTRADO' : 'SIN CONSULTAR')}"` },
      { key: 'fec_afil_sbs', label: 'FECHA DE AFILIACIÓN (SBS)', get: (w) => `"${w.sbs_resultado?.fecha_afiliacion || '-'}"` },
      { key: 'estado_sbs', label: 'ESTADO SBS', get: (w) => `"${w.semaforo_texto ? w.semaforo_texto.replace(/\n/g, ' ') : (w.semaforo || '')}"` }
    ];
  } else {
    // Definición de columnas exportables generales
    const columnDefs = [
      { key: 'num', label: 'N°', get: (w) => w.num },
      { key: 'dni', label: 'DNI', get: (w) => `"${w.dni || ''}"` },
      { key: 'worker', label: 'APELLIDOS Y NOMBRES', get: (w) => `"${w.apellidos_nombres || w.nombre_completo || ''}"` },
      { key: 'regimen', label: 'REGIMEN SIGA', get: (w) => `"${splitRegimenPrevisional(w).regimen || ''}"` },
      { key: 'previsional', label: 'PREVISIONAL SIGA', get: (w) => `"${splitRegimenPrevisional(w).previsional || ''}"` },
      { key: 'afiliacion', label: 'FECHA AFILIACION SIGA', get: (w) => `"${w.afiliacion_siga || ''}"` },
      { key: 'cuspp', label: 'CUSPP', get: (w) => `"${w.cuspp_siga || w.sbs_resultado?.cuspp || ''}"` },
      { key: 'sbs', label: 'CONSULTA SBS', get: (w) => `"${w.sbs_resultado?.afp || (w.sbs_resultado ? 'CONSULTADO' : 'SIN CONSULTAR')}"` },
      { key: 'semaforo', label: 'ESTADO VALIDACION', get: (w) => `"${w.semaforo_texto ? w.semaforo_texto.replace(/\n/g, ' ') : (w.semaforo || 'PENDIENTE')}"` },
      { key: 'afpnet', label: 'CONSULTA AFPNET', get: (w) => `"${w.afpnet_resultado?.afp || w.afpnet_resultado?.estado || '-'}"` },
      { key: 'nacim', label: 'FECHA NACIMIENTO', get: (w) => `"${w.fecha_nacimiento || ''}"` },
      { key: 'cargo', label: 'CARGO / DEPENDENCIA', get: (w) => `"${w.cargo || ''}"` }
    ];
    activeCols = columnDefs.filter(c => visibleColumns[c.key] !== false);
  }

  if (activeCols.length === 0) {
    alert('Debe tener al menos una columna seleccionada para exportar.');
    return;
  }

  const timestamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
  const fileBase = isSimple ? 'consulta_simple_sbs' : 'reporte_previsional';

  if (format === 'csv') {
    const headers = activeCols.map(c => `"${c.label}"`).join(';');
    const rows = workers.map(w => activeCols.map(c => c.get(w)).join(';'));
    const csvContent = '\uFEFF' + [headers, ...rows].join('\r\n');
    downloadBlob(csvContent, `${fileBase}_${timestamp}.csv`, 'text/csv;charset=utf-8;');
  } else if (format === 'pdf') {
    const doc = new jsPDF({ orientation: 'landscape', unit: 'pt' });
    doc.setFontSize(12);
    const title = isSimple
      ? 'Reporte de Consulta Simple SBS - MPFN'
      : 'Reporte de Verificaci\u00F3n del Sistema Previsional - MPFN';
    doc.text(title, 24, 24);
    autoTable(doc, {
      startY: 36,
      head: [activeCols.map(c => c.label)],
      body: workers.map(w => activeCols.map(c => String(c.get(w)).replace(/^"|"$/g, ''))),
      styles: { fontSize: 7, cellPadding: 3 },
      headStyles: { fillColor: [15, 31, 56], textColor: 255 },
      margin: { left: 20, right: 20 }
    });
    doc.save(`${fileBase}_${timestamp}.pdf`);
  } else {
    // Formato Excel HTML table compatible directo con Microsoft Excel (.xls)
    const headersHtml = activeCols.map(c => `<th style="background:#0f1f38;color:#ffffff;border:1px solid #ddd;padding:6px;font-family:Calibri;">${c.label}</th>`).join('');
    const rowsHtml = workers.map(w => {
      const cells = activeCols.map(c => {
        const val = String(c.get(w)).replace(/^"|"$/g, '');
        const isText = c.key === 'dni' || c.key.includes('cuspp');
        const style = isText
          ? 'border:1px solid #ddd;padding:5px;font-family:Calibri;mso-number-format:"\\@";'
          : 'border:1px solid #ddd;padding:5px;font-family:Calibri;';
        return `<td style="${style}">${escapeXml(val)}</td>`;
      }).join('');
      return `<tr>${cells}</tr>`;
    }).join('');

    const excelHtml = `
      <html xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:x="urn:schemas-microsoft-com:office:excel" xmlns="http://www.w3.org/TR/REC-html40">
      <head><meta charset="utf-8"/><title>${isSimple ? 'Consulta Simple SBS' : 'Reporte Previsional MPFN'}</title></head>
      <body>
        <table border="1">
          <thead><tr>${headersHtml}</tr></thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </body></html>
    `;
    downloadBlob(excelHtml, `${fileBase}_${timestamp}.xls`, 'application/vnd.ms-excel;charset=utf-8;');
  }
}

function escapeXml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;');
}

export async function exportAfiliacionReport(workers = []) {
  if (!workers || workers.length === 0) {
    alert('No hay registros para exportar en el formato de afiliación.');
    return false;
  }

  try {
    const response = await fetch('/api/afpnet/export-afiliacion', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({ workers })
    });

    if (!response.ok) {
      const err = await response.json().catch(() => ({}));
      throw new Error(err.error || `Error del servidor HTTP ${response.status}`);
    }

    const blob = await response.blob();
    const disposition = response.headers.get('Content-Disposition') || '';
    const match = disposition.match(/filename="?([^";]+)"?/i);
    const filename = match ? match[1] : `Carga_Masiva_Afiliacion_AFPnet_${Date.now()}.xls`;

    downloadBlob(blob, filename, 'application/vnd.ms-excel');
    return true;
  } catch (err) {
    console.error('Error exportando reporte oficial de afiliación:', err);
    alert(`Error al generar el reporte oficial de afiliación: ${err.message}`);
    return false;
  }
}

export function downloadBlob(content, filename, mimeType) {
  const blob = content instanceof Blob ? content : new Blob([content], { type: mimeType });
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.URL.revokeObjectURL(url);
}

export async function downloadPlantillaAltas() {
  try {
    const res = await fetch('/api/plantilla-altas');
    if (res.ok) {
      const blob = await res.blob();
      downloadBlob(blob, 'plantilla_altas_verificacion.xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
      return;
    }
  } catch (_) {}

  // Fallback universal a descarga directa en formato Excel
  const headers = [
    'DNI', 'APE_PAT', 'APE_MAT', 'NOM_EMP', 'PREVISIONA', 'CUSPP', 'AFILIACION',
    'NACIM', 'SEXO', 'CARGO', 'MONTO_MENS', 'DIRE_EMAI_', 'CELULAR', 'DIRECCION',
    'DEPARTAMEN', 'PROVINCIA', 'DISTRITO'
  ];
  const sampleRows = [
    ['76534985', 'ABREGU', 'HUAMAN', 'JOSE RENAN', 'HABITAT', '659051JAHEM9', '02/09/2026', '22/04/1998', 'M', 'ASISTENTE ADMINISTRATIVO', '2800', 'renan.abregu@mpfn.gob.pe', '962939689', 'JR. PEDRO BERMUDEZ 113', 'LIMA', 'LIMA', 'SAN MARTIN DE PORRES'],
    ['45892134', 'QUISPE', 'RODRIGUEZ', 'CARLOS ALBERTO', 'SNP (ONP)', '', '', '15/08/1989', 'M', 'ESPECIALISTA LEGAL', '3500', 'carlos.quispe@mpfn.gob.pe', '987654321', 'AV. ABANCAY 491', 'LIMA', 'LIMA', 'LIMA'],
    ['71234567', 'FLORES', 'MENDOZA', 'MARIA ELENA', 'SIN AFILIACION', '', '', '10/11/2001', 'F', 'ANALISTA', '2500', 'maria.flores@gmail.com', '912345678', 'CALLE LOS PINOS 245', 'LIMA', 'LIMA', 'MIRAFLORES']
  ];

  const headersHtml = headers.map(h => `<th style="background:#0f1f38;color:#ffffff;border:1px solid #ddd;padding:8px;font-family:Calibri;">${h}</th>`).join('');
  const rowsHtml = sampleRows.map(row => {
    const cells = row.map(c => `<td style="border:1px solid #ddd;padding:6px;font-family:Calibri;">${c}</td>`).join('');
    return `<tr>${cells}</tr>`;
  }).join('');

  const excelHtml = `
    <html xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:x="urn:schemas-microsoft-com:office:excel" xmlns="http://www.w3.org/TR/REC-html40">
    <head><meta charset="utf-8"/><title>Plantilla Altas MPFN</title></head>
    <body>
      <table border="1">
        <thead><tr>${headersHtml}</tr></thead>
        <tbody>${rowsHtml}</tbody>
      </table>
    </body></html>
  `;
  downloadBlob(excelHtml, 'plantilla_altas_verificacion.xls', 'application/vnd.ms-excel;charset=utf-8;');
}

export async function downloadPlantillaConsultaSimple() {
  try {
    const res = await fetch('/api/plantilla-consulta-simple');
    if (res.ok) {
      const blob = await res.blob();
      downloadBlob(blob, 'plantilla_consulta_simple.xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
      return;
    }
  } catch (_) {}

  // Fallback universal a descarga directa en formato Excel
  const headers = ['DNI', 'APELLIDO_PATERNO', 'APELLIDO_MATERNO', 'NOMBRES'];
  const sampleRows = [
    ['76534985', 'ABREGU', 'HUAMAN', 'JOSE RENAN'],
    ['45892134', 'QUISPE', 'RODRIGUEZ', 'CARLOS ALBERTO'],
    ['71234567', 'FLORES', 'MENDOZA', 'MARIA ELENA']
  ];

  const headersHtml = headers.map(h => `<th style="background:#0f1f38;color:#ffffff;border:1px solid #ddd;padding:8px;font-family:Calibri;">${h}</th>`).join('');
  const rowsHtml = sampleRows.map(row => {
    const cells = row.map(c => `<td style="border:1px solid #ddd;padding:6px;font-family:Calibri;">${c}</td>`).join('');
    return `<tr>${cells}</tr>`;
  }).join('');

  const excelHtml = `
    <html xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:x="urn:schemas-microsoft-com:office:excel" xmlns="http://www.w3.org/TR/REC-html40">
    <head><meta charset="utf-8"/><title>Plantilla Consulta Simple MPFN</title></head>
    <body>
      <table border="1">
        <thead><tr>${headersHtml}</tr></thead>
        <tbody>${rowsHtml}</tbody>
      </table>
    </body></html>
  `;
  downloadBlob(excelHtml, 'plantilla_consulta_simple.xls', 'application/vnd.ms-excel;charset=utf-8;');
}
