---
title: REST API Fundamentals
slug: rest-api-fundamentals
tags: rest-api, http, api-design
---

# Resources and methods

REST is an architectural style for networked applications that models the system as addressable resources manipulated through a uniform interface. A resource is any thing a client cares about, such as a user, an order, or a roadmap, and each resource has its own URL. Good REST URLs name nouns rather than verbs, so `/api/roadmaps/12` is preferred over an action-style path like `/api/getRoadmap`. The HTTP method carries the verb: GET reads a resource, POST creates a new subordinate resource, PUT replaces a resource, PATCH updates part of a resource, and DELETE removes it. PATCH is the right method when the client sends only the fields it wants to change, while PUT expects the complete replacement representation. A safe method is one that does not change server state, and GET, HEAD and OPTIONS are the safe methods.

# Status codes

A status code is a three-digit number in the response that tells the client what happened, and its first digit gives the class of outcome. Codes in the 2xx range mean success, 3xx mean redirection, 4xx mean the client made a mistake, and 5xx mean the server failed. The code 200 OK is the normal success response for a read, and 201 Created is the correct response after a POST that created a new resource, usually with a Location header. The code 204 No Content means the request succeeded and there is deliberately no body, which suits DELETE. The code 400 Bad Request means the request was malformed, 401 Unauthorized means authentication is missing or invalid, 403 Forbidden means the caller is authenticated but not permitted, and 404 Not Found means the resource does not exist. The code 422 is commonly used for a well-formed request that fails validation, and 500 Internal Server Error means an unhandled server fault.

# Statelessness and contracts

Statelessness means every request carries all the information needed to process it, so the server keeps no client session between calls. Because the server holds no session, credentials travel with each request, typically as a bearer token in the Authorization header. A token-based scheme such as JWT encodes the user identity and an expiry, and the server verifies the signature instead of looking up a session record. Statelessness is what allows an API to scale horizontally, since any instance can serve any request. Idempotency means that repeating a request has the same effect as making it once, which is true of GET, PUT and DELETE but not of POST. A consistent error contract, such as a JSON body with a machine-readable code and a human-readable message, lets clients handle failures without parsing prose.

# Versioning and pagination

Versioning is the practice of exposing a new API surface without breaking existing clients, most simply by prefixing paths with `/v1`. A breaking change is any change that could make a previously valid client request fail, such as removing a field or tightening validation. Pagination is the practice of returning results in bounded pages instead of one unbounded list, which protects both the server and the client. Cursor pagination returns an opaque marker pointing at the next page, and it stays correct when rows are inserted while the client is paging. Content negotiation means the client states the representation it wants through the Accept header, and JSON is the usual default for modern web APIs.
