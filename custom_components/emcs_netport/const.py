DOMAIN = "emcs_netport"

CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_SUPPRESS_TEST_FIRE = "suppress_test_fire"
CONF_EXTRA_PAGES = "extra_pages"

DEFAULT_SCAN_INTERVAL = 60  # seconds
DEFAULT_EXTRA_PAGES = 0  # 0 = first page only

BASE_URL = "https://www.emcs-netport.com"
LOGIN_PATH = "/Customer/Security/Login?ReturnUrl=%2fmobile"
DETAILS_PATH = "/Customer/Customer/Details"
HISTORY_PATH = "/Customer/Customer/History"
MORE_HISTORY_PATH = "/Customer/Customer/GetMoreHistoryResults"
