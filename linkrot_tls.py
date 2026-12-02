import ssl

from linkrot import downloader


# linkrot passes this shared context to its status checks and PDF downloads.
downloader.ssl_unverified_context = ssl.create_default_context()

get_status_code = downloader.get_status_code
sanitize_url = downloader.sanitize_url
