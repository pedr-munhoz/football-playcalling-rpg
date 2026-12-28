# Traceability: #1
Feature: The app reports its version

  Rule: The page shows the backend's version

    Scenario: The backend reports its version
      Given the backend's version is "1.0.0"
      When the developer opens the page
      Then the page shows only "Version 1.0.0"

  Rule: A backend error shows what the backend responded

    @negative
    Scenario: The backend responds with an error
      Given the backend responds "500: Internal Server Error"
      When the developer opens the page
      Then the page shows "500: Internal Server Error"

  Rule: No answer or no version shows "System unavailable"

    @negative
    Scenario: The backend does not answer in time
      Given the backend does not answer
      When the developer opens the page
      And 10 seconds pass
      Then the page shows "System unavailable"

    @negative
    Scenario: The backend is switched off
      Given the backend is switched off
      When the developer opens the page
      Then the page shows "System unavailable" within 1 second

    @negative
    Scenario: The backend answers with an empty version
      Given the backend answers normally with an empty version
      When the developer opens the page
      Then the page shows "System unavailable"

  Rule: A backend error is recorded and can be read in Grafana

    @negative
    Scenario: A backend error is recorded
      Given the frontend's version is "1.0.0"
      And the backend's version is "1.0.0"
      And the backend responds "500: Internal Server Error"
      When the developer opens the page
      Then Grafana has a record of the failure with its time and
        | frontend version | backend version | error                      |
        | 1.0.0            | 1.0.0           | 500: Internal Server Error |

  Rule: Each "System unavailable" failure is recorded and can be read in Grafana

    @negative
    Scenario: A timeout is recorded
      Given the frontend's version is "1.0.0"
      And the backend does not answer
      When the developer opens the page
      And 10 seconds pass
      Then Grafana has a record of the failure with its time and
        | frontend version | backend version | error   |
        | 1.0.0            | unavailable     | timeout |

    @negative
    Scenario: A switched-off backend is recorded
      Given the frontend's version is "1.0.0"
      And the backend is switched off
      When the developer opens the page
      Then Grafana has a record of the failure with its time and
        | frontend version | backend version | error       |
        | 1.0.0            | unavailable     | unreachable |

    @negative
    Scenario: An empty version is recorded
      Given the frontend's version is "1.0.0"
      And the backend answers normally with an empty version
      When the developer opens the page
      Then Grafana has a record of the failure with its time and
        | frontend version | backend version | error         |
        | 1.0.0            | unavailable     | empty version |

  Rule: A new release shows on reload

    Scenario: The page is reloaded after a release
      Given the page is open and shows "Version 1.0.0"
      When version "1.0.1" is released
      And the developer reloads the page
      Then the page shows "Version 1.0.1"

    Scenario: The page stays open after a release
      Given the page is open and shows "Version 1.0.0"
      When version "1.0.1" is released
      And the page stays open for 30 seconds
      Then the page still shows "Version 1.0.0"
