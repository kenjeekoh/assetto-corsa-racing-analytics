# Assetto Corsa Racing Analytics

A Python ETL pipeline and Power BI dashboard for analyzing Assetto Corsa driving performance.

## Power BI dashboard

The Driver Performance Overview shows best and average lap times, lap consistency, sector performance, and a lap-by-lap breakdown that includes cuts and invalid laps.

![Driver Performance Overview for a recorded Spa session](docs/screenshots/dashboard-overview.png)

*Shown with a recorded BMW Z4 GT3 session at Spa on May 5, 2026.*

## Sample data

[`samples/example-session.json`](samples/example-session.json) is a synthetic single-driver session for testing the ETL. It contains one valid lap and one lap with a cut.