"""Failure type raised by the Git client; carries a fixed code and never remote text."""

from typing import Literal

GitCode = Literal[
    "git_not_https",
    "git_userinfo_refused",
    "git_address_refused",
    "git_timeout",
    "git_tls",
    "git_network",
    "git_status",
    "git_auth_failed",
    "git_repository_not_found",
    "git_too_many_redirects",
    "git_redirect_refused",
    "git_protocol_unsupported",
    "git_object_format_unsupported",
    "git_ref_not_found",
    "git_path_not_found",
    "git_not_a_file",
    "git_symlink_refused",
    "git_submodule_refused",
    "git_lfs_refused",
    "git_file_too_large",
    "git_too_large",
    "git_invalid_response",
    "git_remote_error",
    "git_busy",
    "git_commit_not_fetchable",
]


class GitFailure(Exception):
    def __init__(self, code: GitCode) -> None:
        super().__init__(code)
        self.code: GitCode = code
