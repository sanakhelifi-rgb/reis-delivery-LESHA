# REIS KYC REST API Reference

- **Product**: Reis RCS™
- **Version**: v4.1.1
- **Base URL**: `http://localhost:8080/kyc-web-restful`
- **Auth**: Token-based (x-auth-token header)
- **Spec file**: `reis-kyc-api-v4.1.1.openapi.json`

## Live Documentation Links

- **Swagger UI**: http://localhost:8080/kyc-web-restful/swagger-ui/index.html
- **OpenAPI JSON**: http://localhost:8080/kyc-web-restful/v3/api-docs/Reis%20KYC%20API

> **Note**: The Swagger UI page is publicly accessible. The JSON spec is available via the named URL above (the generic `/v3/api-docs` returns 403).
> To refresh the local spec file, re-fetch from the JSON URL above.

## API Groups

### Authentication API (4 endpoints)

  - `POST /xauth/verify` — Verify OTP
  - `POST /xauth/logout` — Logout from REIS RCS
  - `POST /xauth/authenticate` — Token based authentication, users should use their username and password in order to obtain a
token which allows them to use the other web-services. This method should be called prior to using
any other APIs.

  - `GET /xauth/refreshtoken` — Refresh the current auth token before it expire

### Customers API (14 endpoints)

  - `POST /customers/v2/upsert-connexions-customer` — upsertConnexionsCustomerV2
  - `POST /customers/upsert-connexions-customer` — upsertConnexionsCustomerV1
  - `POST /customers/v1/upsert-connexions-customer` — upsertConnexionsCustomerV1_1
  - `POST /customers/updatecustomerdecision` — updateCustomerDecision
  - `POST /customers/query` — queryCustomer
  - `GET /customers/v2/getentitytype/{id}` — findEntityTypeByCustomer
  - `GET /customers/getstatuscustomer/{id}/{system}` — getStatusCustomer
  - `GET /customers/v1/getstatuscustomer/{id}/{system}` — getStatusCustomer_1
  - `GET /customers/getstatuscustomer` — getStatusCustomer2
  - `GET /customers/v1/getstatuscustomer` — getStatusCustomer2_1
  - `GET /customers/v1/getstatus/{id}` — getStatus
  - `GET /customers/getstatus/{id}` — getStatus_1
  - `GET /customers/getentitytype/{id}` — findOne
  - `GET /customers/v1/getentitytype/{id}` — findOne_1

### Customers data API (2 endpoints)

  - `POST /customers-data/v1/partialUpdateCustomer` — partialUpdateCustomers
  - `POST /customers-data/v1/mergeCustomer` — mergeCustomers

### EFT (7 endpoints)

  - `POST /eft/validate` — validate
  - `POST /eft/scan` — scan_2
  - `POST /eft/v1/scan` — scan_3
  - `POST /eft/scanFile/system/{systemName}` — scanFileFromSpecificSystem
  - `POST /eft/scanFile/{filterResults}` — scanFile
  - `POST /eft/scanFile` — scanFile_1
  - `POST /eft/v2/scan` — scanFile_2

### Onboarding (8 endpoints)

  - `POST /onboarding/v2/searchOnboardCustomer` — Perform search and risk calculation of the customer.
  - `POST /onboarding/searchOnboardCustomer` — Perform search and risk calculation of the customer.
  - `POST /onboarding/v1/searchOnboardCustomer` — Perform search and risk calculation of the customer.
  - `POST /onboarding/v1/onboardCustomer` — onboardCustomer
  - `POST /onboarding/onboardCustomer` — onboardCustomer_1
  - `POST /onboarding/onboard` — onboard
  - `POST /onboarding/v1/onboard` — onboard_1
  - `POST /onboarding/startOnboardingWF` — create/update a customer and its relationships and start the WF related to the form ID.

### Search API (22 endpoints)

  - `POST /search/v2/updateAction` — setActionOnResultV2
  - `POST /search/v2/updateActionRaisons` — setActionRaisonsOnResult
  - `POST /search/v2/deleteAction` — deleteActionOnResult
  - `POST /search/updateAction` — setActionOnResult
  - `POST /search/v1/updateAction` — setActionOnResult_1
  - `POST /search/v1/searchVehicleCustomer` — searchVehicleCustomer
  - `POST /search/searchVehicleCustomer` — searchVehicleCustomer_1
  - `POST /search/v1/searchPersonCustomer` — searchPersonCustomer
  - `POST /search/searchPersonCustomer` — searchPersonCustomer_1
  - `POST /search/v1/searchEntityCustomer` — searchEntityCustomer
  - `POST /search/searchEntityCustomer` — searchEntityCustomer_1
  - `POST /search/getSearchDecision` — getSearchDecision
  - `POST /search/v1/getSearchDecision` — getSearchDecision_1
  - `POST /search/v1/disconfirmSearchResults` — disconfirmSearchResults
  - `POST /search/disconfirmSearchResults` — disconfirmSearchResults_1
  - `POST /search/v1/confirmSearchResults` — confirmSearchResults
  - `POST /search/confirmSearchResults` — confirmSearchResults_1
  - `POST /search/deleteAction` — deleteActionOnResult_1
  - `GET /search/v2/getsearchresult/{id}` — getSearchResult
  - `GET /search/v1/getSearchDecisions/{id}` — getSearchDecisions
  - `GET /search/getSearchDecisions/{id}` — getSearchDecisions_1
  - `GET /search/getsearchresult/{id}` — getSearchResult_1

### TFS (4 endpoints)

  - `POST /tfs/v1/search` — search
  - `POST /tfs/search` — search_1
  - `POST /tfs/scan` — scan
  - `POST /tfs/v1/scan` — scan_1

### TFSConfig (10 endpoints)

  - `POST /tfsconfig/updateruleconfig` — updateConfig
  - `POST /tfsconfig/v1/updateruleconfig` — updateConfig_1
  - `POST /tfsconfig/updateconfig` — updateConfig_2
  - `POST /tfsconfig/v1/updateconfig` — updateConfig_3
  - `GET /tfsconfig/v1/getruleconfig` — getRuleConfigs
  - `GET /tfsconfig/getruleconfig` — getRuleConfigs_1
  - `GET /tfsconfig/v1/getlastruleconfig` — getLastRuleConfigs
  - `GET /tfsconfig/getlastruleconfig` — getLastRuleConfigs_1
  - `GET /tfsconfig/v1/getconfig` — getConfig
  - `GET /tfsconfig/getconfig` — getConfig_1

### TFSHistory (8 endpoints)

  - `GET /tfshistory/v1/getsearchdetail/{id}` — getSearchResultDetail
  - `GET /tfshistory/getsearchdetail/{id}` — getSearchResultDetail_1
  - `GET /tfshistory/getscandetail/{id}` — getScanResultDetail
  - `GET /tfshistory/v1/getscandetail/{id}` — getScanResultDetail_1
  - `GET /tfshistory/v1/getscandetail-by-queryId/{queryId}` — getScanResultDetail_2
  - `GET /tfshistory/getscandetail-by-queryId/{queryId}` — getScanResultDetail_3
  - `GET /tfshistory/getscandetail-by-code/{txRef}` — getScanResultDetail_4
  - `GET /tfshistory/v1/getscandetail-by-code/{txRef}` — getScanResultDetail_5

### seach-result-action-comment-controller (2 endpoints)

  - `GET /searchResultComments/find-by-search-query-result/{searchQueryId}/{personId}` — getSearchResultComment
  - `GET /searchResultComments/find-by-search-query-result/{searchQueryId}/{personId}/{decision}` — getSearchResultComment_1

