/**
 * API para configuración y verificación SBS real
 */
import { apiRequest } from './client';

export async function getSbsConfig() {
  return await apiRequest('/api/sbs/config', {
    method: 'GET'
  });
}

export async function saveSbsConfig(config) {
  return await apiRequest('/api/sbs/config', {
    method: 'POST',
    body: JSON.stringify(config)
  });
}

export async function verifyWorkerSBS(worker, executionId = null) {
  return await apiRequest('/api/sbs/verify-worker', {
    method: 'POST',
    body: JSON.stringify({
      dni: worker.dni || '',
      ape_paterno: worker.ape_paterno || '',
      ape_materno: worker.ape_materno || '',
      primer_nombre: worker.primer_nombre || '',
      segundo_nombre: worker.segundo_nombre || '',
      nombres: worker.nombres || '',
      apellidos_ambiguo: Boolean(worker.apellidos_ambiguo),
      apellidos_raw: worker.apellidos_raw || '',
      apellidos_fuente: worker.apellidos_fuente || '',
      mode: worker.mode || '',
      previsiona_siga: worker.previsiona_siga || '',
      regimen_siga: worker.regimen_siga || '',
      cuspp_siga: worker.cuspp_siga || '',
      execution_id: executionId || undefined
    })
  });
}

export async function getSbsAttempts() {
  return await apiRequest('/api/sbs/attempts', {
    method: 'GET'
  });
}

export async function stopSBS() {
  return await apiRequest('/api/sbs/stop', {
    method: 'POST'
  });
}
