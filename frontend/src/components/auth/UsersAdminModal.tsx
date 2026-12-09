import React, { useEffect, useState } from "react";
import { X, Users, Shield, ShieldOff, Trash2, UserPlus, CheckCircle2, Ban, AlertCircle } from "lucide-react";
import {
  AdminUserItem,
  fetchAdminUsers,
  createAdminUser,
  updateAdminUser,
  deleteAdminUser,
} from "../../api/client";

interface UsersAdminModalProps {
  isOpen: boolean;
  onClose: () => void;
  currentUserId: string;
}

export const UsersAdminModal: React.FC<UsersAdminModalProps> = ({
  isOpen,
  onClose,
  currentUserId,
}) => {
  const [users, setUsers] = useState<AdminUserItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Create user form
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [isAdmin, setIsAdmin] = useState(false);
  const [workspaceName, setWorkspaceName] = useState("");
  const [creating, setCreating] = useState(false);

  const loadUsers = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchAdminUsers();
      setUsers(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load users.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (isOpen) {
      loadUsers();
    }
  }, [isOpen]);

  if (!isOpen) return null;

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setCreating(true);
    try {
      await createAdminUser({
        full_name: fullName.trim(),
        email: email.trim(),
        password,
        is_platform_admin: isAdmin,
        workspace_name: workspaceName.trim() || undefined,
      });
      setFullName("");
      setEmail("");
      setPassword("");
      setIsAdmin(false);
      setWorkspaceName("");
      setShowCreateForm(false);
      await loadUsers();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create user.");
    } finally {
      setCreating(false);
    }
  };

  const handleToggleAdmin = async (u: AdminUserItem) => {
    setError(null);
    try {
      const updated = await updateAdminUser(u.id, {
        is_platform_admin: !u.is_platform_admin,
      });
      setUsers((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update role.");
    }
  };

  const handleToggleActive = async (u: AdminUserItem) => {
    setError(null);
    try {
      const updated = await updateAdminUser(u.id, {
        is_active: !u.is_active,
      });
      setUsers((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update user status.");
    }
  };

  const handleDelete = async (u: AdminUserItem) => {
    if (!window.confirm(`Delete user "${u.full_name}" (${u.email})?`)) return;
    setError(null);
    try {
      await deleteAdminUser(u.id);
      setUsers((prev) => prev.filter((item) => item.id !== u.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete user.");
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-3xl tactile-convex rounded-2xl border border-surface-border p-6 space-y-5 font-mono max-h-[85vh] flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-surface-border pb-3">
          <div className="flex items-center space-x-3">
            <div className="w-9 h-9 rounded-lg tactile-concave flex items-center justify-center text-brand-400 border border-brand-500/20">
              <Users className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-white uppercase tracking-wider">
                Platform Users & Admins
              </h2>
              <p className="text-[11px] text-gray-400">
                Manage user accounts, platform admin privileges, and account status
              </p>
            </div>
          </div>

          <div className="flex items-center space-x-2">
            <button
              type="button"
              onClick={() => setShowCreateForm((v) => !v)}
              className="tactile-btn px-3 py-1.5 rounded-lg border border-brand-500/40 bg-brand-500/10 text-xs text-brand-300 hover:text-white flex items-center space-x-1.5 cursor-pointer"
            >
              <UserPlus className="w-3.5 h-3.5" />
              <span>{showCreateForm ? "Close Form" : "Add User"}</span>
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg tactile-btn text-gray-400 hover:text-white cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {error && (
          <div className="p-3 rounded-lg bg-red-950/40 border border-red-500/40 text-red-300 text-xs flex items-center space-x-2">
            <AlertCircle className="w-4 h-4 shrink-0 text-red-400" />
            <span>{error}</span>
          </div>
        )}

        {/* Create User Form */}
        {showCreateForm && (
          <form
            onSubmit={handleCreate}
            className="p-4 rounded-xl tactile-concave border border-surface-border space-y-3"
          >
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div>
                <label className="block text-[10px] text-gray-400 uppercase mb-1">Full Name</label>
                <input
                  type="text"
                  required
                  minLength={2}
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Jane Doe"
                  className="w-full bg-surface-base rounded-lg border border-surface-border px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                />
              </div>
              <div>
                <label className="block text-[10px] text-gray-400 uppercase mb-1">Email</label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="jane@organization.local"
                  className="w-full bg-surface-base rounded-lg border border-surface-border px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                />
              </div>
              <div>
                <label className="block text-[10px] text-gray-400 uppercase mb-1">Password</label>
                <input
                  type="password"
                  required
                  minLength={4}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Min 4 characters"
                  className="w-full bg-surface-base rounded-lg border border-surface-border px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                />
              </div>
              <div>
                <label className="block text-[10px] text-gray-400 uppercase mb-1">
                  Initial Workspace (Optional)
                </label>
                <input
                  type="text"
                  value={workspaceName}
                  onChange={(e) => setWorkspaceName(e.target.value)}
                  placeholder="Auto-named if empty"
                  className="w-full bg-surface-base rounded-lg border border-surface-border px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                />
              </div>
            </div>
            <div className="flex items-center justify-between pt-1">
              <label className="flex items-center space-x-2 text-xs text-gray-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={isAdmin}
                  onChange={(e) => setIsAdmin(e.target.checked)}
                  className="rounded border-surface-border bg-surface-base text-brand-500"
                />
                <span>Grant Platform Admin privileges</span>
              </label>
              <button
                type="submit"
                disabled={creating}
                className="px-4 py-1.5 rounded-lg bg-brand-600 hover:bg-brand-500 text-white text-xs font-bold cursor-pointer disabled:opacity-50"
              >
                {creating ? "Creating..." : "Create User"}
              </button>
            </div>
          </form>
        )}

        {/* Users List */}
        <div className="flex-1 overflow-y-auto space-y-2 pr-1">
          {loading ? (
            <div className="py-10 text-center text-xs text-gray-400">Loading users...</div>
          ) : users.length === 0 ? (
            <div className="py-10 text-center text-xs text-gray-500">No users found.</div>
          ) : (
            users.map((u) => {
              const isSelf = u.id === currentUserId;
              return (
                <div
                  key={u.id}
                  className="p-3 rounded-xl bg-surface-base/70 border border-surface-border flex items-center justify-between gap-3"
                >
                  <div className="min-w-0">
                    <div className="flex items-center space-x-2">
                      <span className="text-xs font-bold text-white truncate">{u.full_name}</span>
                      {u.is_platform_admin && (
                        <span className="text-[10px] px-1.5 py-0.5 rounded bg-brand-500/20 text-brand-300 border border-brand-500/40 font-bold">
                          ADMIN
                        </span>
                      )}
                      {!u.is_active && (
                        <span className="text-[10px] px-1.5 py-0.5 rounded bg-red-500/20 text-red-300 border border-red-500/40 font-bold">
                          DISABLED
                        </span>
                      )}
                      {isSelf && (
                        <span className="text-[10px] text-emerald-400">(You)</span>
                      )}
                    </div>
                    <div className="text-[11px] text-gray-400 truncate">
                      {u.email} · {u.workspaces_count} workspace(s)
                    </div>
                  </div>

                  <div className="flex items-center space-x-1.5 shrink-0">
                    <button
                      type="button"
                      disabled={isSelf}
                      onClick={() => handleToggleAdmin(u)}
                      title={u.is_platform_admin ? "Revoke Platform Admin" : "Promote to Platform Admin"}
                      className="tactile-btn px-2.5 py-1.5 rounded-lg border border-surface-border text-[11px] text-gray-300 hover:text-white flex items-center space-x-1 cursor-pointer disabled:opacity-35 disabled:cursor-not-allowed"
                    >
                      {u.is_platform_admin ? (
                        <>
                          <ShieldOff className="w-3.5 h-3.5 text-amber-400" />
                          <span>Demote</span>
                        </>
                      ) : (
                        <>
                          <Shield className="w-3.5 h-3.5 text-brand-400" />
                          <span>Make Admin</span>
                        </>
                      )}
                    </button>

                    <button
                      type="button"
                      disabled={isSelf}
                      onClick={() => handleToggleActive(u)}
                      title={u.is_active ? "Disable account" : "Enable account"}
                      className="tactile-btn p-1.5 rounded-lg border border-surface-border text-gray-400 hover:text-white cursor-pointer disabled:opacity-35 disabled:cursor-not-allowed"
                    >
                      {u.is_active ? (
                        <Ban className="w-3.5 h-3.5 text-amber-400" />
                      ) : (
                        <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                      )}
                    </button>

                    <button
                      type="button"
                      disabled={isSelf}
                      onClick={() => handleDelete(u)}
                      title="Delete user"
                      className="tactile-btn p-1.5 rounded-lg border border-surface-border text-gray-400 hover:text-red-400 cursor-pointer disabled:opacity-35 disabled:cursor-not-allowed"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
};
