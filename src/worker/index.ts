import { DurableObject, WorkerEntrypoint } from 'cloudflare:workers';

interface Env {
  AQUAGUARD_DB: D1Database;
  AQUAGUARD_CONTAINER: DurableObjectNamespace<AquaGuardContainer>;
  SECRET_KEY: string;
  DEVICE_API_TOKEN?: string;
  SUPER_ADMIN_USERNAME?: string;
  SUPER_ADMIN_PASSWORD?: string;
  DISPENSE_FLOW_RATE_LPM?: string;
  FILTER_SERVICE_INTERVAL_DAYS?: string;
  DEVICE_HEARTBEAT_TIMEOUT_SECONDS?: string;
}

interface D1StatementInput {
  sql: string;
  params?: (string | number | boolean | null)[];
}

function isStatement(value: unknown): value is D1StatementInput {
  if (typeof value !== 'object' || value === null) return false;
  const statement = value as Record<string, unknown>;
  return typeof statement.sql === 'string'
    && statement.sql.length > 0
    && (statement.params === undefined || Array.isArray(statement.params));
}

// Exposes only parameterized single and bounded batch statements to the container.
export class D1Gateway extends WorkerEntrypoint<Env> {
  async fetch(request: Request): Promise<Response> {
    if (request.method !== 'POST') {
      return Response.json({ success: false, error: 'POST required' }, { status: 405 });
    }

    let payload: unknown;
    try {
      payload = await request.json();
    } catch {
      return Response.json({ success: false, error: 'Invalid JSON body' }, { status: 400 });
    }

    try {
      const path = new URL(request.url).pathname;
      if (path === '/query' && typeof payload === 'object' && payload !== null) {
        const query = payload as Record<string, unknown>;
        if (!isStatement(query)) {
          return Response.json({ success: false, error: 'Invalid query statement' }, { status: 400 });
        }
        const result = await this.env.AQUAGUARD_DB
          .prepare(query.sql)
          .bind(...(query.params ?? []))
          .all();
        return Response.json({ success: true, results: result.results });
      }

      if (path === '/batch' && typeof payload === 'object' && payload !== null) {
        const batch = (payload as Record<string, unknown>).statements;
        if (!Array.isArray(batch) || batch.length === 0 || batch.length > 100
          || !batch.every(isStatement)) {
          return Response.json({ success: false, error: 'Invalid batch statements' }, { status: 400 });
        }
        const results = await this.env.AQUAGUARD_DB.batch(
          batch.map((statement) => this.env.AQUAGUARD_DB
            .prepare(statement.sql)
            .bind(...(statement.params ?? []))),
        );
        return Response.json({ success: true, results });
      }

      return Response.json({ success: false, error: 'Unknown D1 gateway endpoint' }, { status: 404 });
    } catch (error) {
      console.error('D1 gateway request failed.', error);
      return Response.json({ success: false, error: 'D1 operation failed' }, { status: 500 });
    }
  }
}

// One Durable Object instance owns the container startup and the proxied app request.
export class AquaGuardContainer extends DurableObject<Env> {
  private starting?: Promise<void>;

  async fetch(request: Request): Promise<Response> {
    this.starting ??= this.startAndWaitForHealth().finally(() => {
      this.starting = undefined;
    });
    await this.starting;

    const container = this.ctx.container;
    if (!container) {
      throw new Error('AquaGuard Container is unavailable in this Durable Object.');
    }

    const url = new URL(request.url);
    url.protocol = 'http:';
    url.host = 'container';
    const forwarded = new Request(url, request);
    forwarded.headers.delete('host');
    return container.getTcpPort(8000).fetch(forwarded);
  }

  // Start once, route D1 through the gateway, and retry until the app reports healthy.
  private async startAndWaitForHealth(): Promise<void> {
    const container = this.ctx.container;
    if (!container) {
      throw new Error('AquaGuard Container is unavailable in this Durable Object.');
    }

    if (!container.running) {
      if (!this.env.SECRET_KEY) {
        throw new Error('Set the SECRET_KEY Worker secret before starting AquaGuard.');
      }
      await container.interceptOutboundHttp(
        'aquaguard.d1',
        this.ctx.exports.D1Gateway({}),
      );
      const env: Record<string, string> = {
        D1_GATEWAY_URL: 'http://aquaguard.d1',
        SESSION_COOKIE_SECURE: 'true',
        PROTOTYPE_MODE: 'false',
        SIMULATE_SENSOR_READINGS: 'false',
      };
      for (const key of ['SECRET_KEY', 'DEVICE_API_TOKEN', 'SUPER_ADMIN_USERNAME', 'SUPER_ADMIN_PASSWORD'] as const) {
        const value = this.env[key];
        if (value) env[key] = value;
      }
      for (const key of ['DISPENSE_FLOW_RATE_LPM', 'FILTER_SERVICE_INTERVAL_DAYS', 'DEVICE_HEARTBEAT_TIMEOUT_SECONDS'] as const) {
        const value = this.env[key];
        if (value !== undefined) env[key] = value;
      }
      container.start({
        image: container.images.base,
        enableInternet: false,
        env,
      });
    }

    await container.setInactivityTimeout(30 * 60 * 1000);
    const port = container.getTcpPort(8000);
    let lastError: unknown;
    for (let attempt = 0; attempt < 60; attempt += 1) {
      try {
        const response = await port.fetch('http://container/health', {
          signal: AbortSignal.timeout(1_000),
        });
        await response.body?.cancel();
        if (!response.ok) {
          throw new Error(`AquaGuard health check returned ${response.status}.`);
        }
        return;
      } catch (error) {
        lastError = error;
        await scheduler.wait(500);
      }
    }
    throw new Error('AquaGuard Container did not become healthy.', { cause: lastError });
  }
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const id = env.AQUAGUARD_CONTAINER.idFromName('aquaguard-production');
    return env.AQUAGUARD_CONTAINER.get(id).fetch(request);
  },
};
