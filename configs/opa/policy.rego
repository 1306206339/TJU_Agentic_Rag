package agent.authz

default allow := {
  "allow": false,
  "reason": "denied by default",
}

read_tools := {
  "search_docs",
  "read_doc",
  "query_library_hours",
  "query_service_contact",
  "open_service_link",
  "recommend_service_entry",
  "query_free_classrooms",
}
draft_tools := {"create_repair_draft"}
write_tools := {"create_ticket_draft"}

allow := {"allow": true, "reason": "read tool allowed"} if {
  input.tool_name in read_tools
}

allow := {"allow": true, "reason": "draft tool allowed"} if {
  input.tool_name in draft_tools
  input.role in {"employee", "manager", "student", "staff"}
}

allow := {"allow": true, "reason": "writer role allowed"} if {
  input.tool_name in write_tools
  input.role == "manager"
}

allow := {"allow": false, "reason": "write tool requires manager"} if {
  input.tool_name in write_tools
  input.role != "manager"
}
