export declare class ConflictError extends Error {}
export declare class Vault {
  get<T = unknown>(name: string, fallback?: T | null): Promise<T | null>;
  update<T = unknown>(name: string, change: (current: T | null) => T | Promise<T>, fallback?: T | null): Promise<T>;
  set<T = unknown>(name: string, value: T): Promise<T>;
  putFile(bytes: Uint8Array): Promise<string>;
  getFile(ref: string): Promise<Buffer>;
  names(): Promise<string[]>;
}
export declare function vaultFromEnv(env?: Record<string, string | undefined>): Vault;
export declare function notify(text: string, chatId?: string): Promise<boolean>;
export declare function telegram<T = any>(method: string, body?: Record<string, unknown> | FormData): Promise<T>;
export declare function seal(plain: Buffer, key: Buffer, label: string): Buffer;
export declare function open(sealed: Buffer, key: Buffer, label: string): Buffer;
