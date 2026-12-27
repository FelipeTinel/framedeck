export interface UserOut {
  id: string;
  email: string;
  display_name: string;
  is_system_admin: boolean;
  created_at: string;
}

export interface UserBriefOut {
  id: string;
  display_name: string;
}

export interface AuthSessionResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: UserOut;
}

export interface RegisterWithInviteRequest {
  invite_token: string;
  email: string;
  display_name: string;
  password: string;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface ResetPasswordRequest {
  token: string;
  new_password: string;
}

export interface WorkflowStage {
  key: string;
  label: string;
  color: string;
}

export interface ProjectSummaryOut {
  id: string;
  name: string;
  slug: string;
  description: string | null;
  role?: "owner" | "member";
  created_at: string;
}

export interface ProjectOut {
  id: string;
  name: string;
  slug: string;
  description: string | null;
  owner_id: string;
  max_file_size_bytes: number;
  workflow_stages: WorkflowStage[];
  created_at: string;
}

export interface CollectionOut {
  id: string;
  project_id: string;
  name: string;
  sort_order: number;
  created_at: string;
}

export interface AssetVersionOut {
  id: string;
  asset_id: string;
  version_number: number;
  preview_url: string;
  preview_width: number;
  preview_height: number;
  has_source: boolean;
  source_filename: string | null;
  source_size_bytes: number | null;
  source_pruned_at: string | null;
  changelog: string;
  created_by: UserBriefOut;
  created_at: string;
  unresolved_comments_count?: number;
}

export interface AssetOut {
  id: string;
  project_id: string;
  collection_id: string;
  name: string;
  sort_order: number;
  status: string;
  current_version_id: string | null;
  locked_by_user_id: string | null;
  locked_at: string | null;
  lock_note: string | null;
  created_at: string;
  updated_at: string;
}

export interface TreeVersionOut {
  id: string;
  version_number: number;
  preview_url: string;
  preview_width: number;
  preview_height: number;
  has_source: boolean;
  source_filename: string | null;
  changelog: string;
  created_by: UserBriefOut;
  created_at: string;
}

export interface TreeAssetOut {
  id: string;
  name: string;
  sort_order: number;
  status: string;
  current_version: TreeVersionOut | null;
}

export interface TreeCollectionOut {
  id: string;
  name: string;
  sort_order: number;
  assets: TreeAssetOut[];
}

export interface ProjectTreeOut {
  project_id: string;
  name: string;
  slug: string;
  max_file_size_bytes: number;
  workflow_stages: WorkflowStage[];
  collections: TreeCollectionOut[];
}

export type AllowedUploadMime =
  | "image/webp"
  | "image/png"
  | "image/jpeg"
  | "image/vnd.adobe.photoshop";

export interface PresignUploadRequest {
  project_id: string;
  sha256: string;
  size_bytes: number;
  mime_type: AllowedUploadMime;
}

export interface PresignUploadResponse {
  already_exists: boolean;
  sha256: string;
  put_url: string | null;
  required_headers: Record<string, string>;
  expires_in_seconds: number;
}

export interface CreateVersionRequest {
  preview_sha256: string;
  preview_width: number;
  preview_height: number;
  source_sha256?: string | null;
  source_filename?: string | null;
  changelog?: string;
  release_lock?: boolean;
}
