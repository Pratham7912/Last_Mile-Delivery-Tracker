import httpx
import logging
from typing import Optional
from config import settings

logger = logging.getLogger(__name__)

def get_status_email_template(order_id: str, status: str, notes: Optional[str] = None) -> str:
    """
    Generates HTML email templates for order status updates.
    """
    notes_html = f"<p><strong>Update Notes:</strong> {notes}</p>" if notes else ""
    return f"""
    <html>
      <body style="font-family: Arial, sans-serif; background-color: #f9f9f9; padding: 20px; color: #333;">
        <div style="max-width: 600px; margin: 0 auto; background-color: #ffffff; padding: 25px; border-radius: 8px; border: 1px solid #e2e8f0; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.1);">
          <h2 style="color: #4f46e5; border-bottom: 2px solid #f1f5f9; padding-bottom: 15px; margin-top: 0;">Order Status Update</h2>
          <p>Dear Customer,</p>
          <p>The status of your delivery order <strong>#{order_id}</strong> has been updated:</p>
          <div style="display: inline-block; padding: 10px 20px; background-color: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; font-weight: bold; font-size: 1.1em; color: #0f172a; margin: 15px 0;">
            {status.upper()}
          </div>
          {notes_html}
          <p>To view the full tracking timeline and live delivery progress, please visit your customer dashboard.</p>
          <div style="margin-top: 25px; border-top: 1px solid #f1f5f9; padding-top: 15px; font-size: 0.85em; color: #64748b;">
            This is an automated notification from the Last-Mile Delivery Tracker platform.<br>
            Logistics Command Center
          </div>
        </div>
      </body>
    </html>
    """

async def send_status_email(to_email: str, order_id: str, status: str, notes: Optional[str] = None) -> bool:
    """
    Sends an email notification via Resend. Falls back to console logger if no API key is configured.
    """
    subject = f"Order #{order_id} Status Update: {status}"
    body_html = get_status_email_template(order_id, status, notes)
    
    if not settings.RESEND_API_KEY:
        logger.info(
            f"[Notification Log - MOCK] Resend API Key is missing. Email contents:\n"
            f"  Recipient: {to_email}\n"
            f"  Subject: {subject}\n"
            f"  Status: {status}\n"
            f"  Notes: {notes}\n"
        )
        return True

    url = "https://api.resend.com/emails"
    headers = {
        "Authorization": f"Bearer {settings.RESEND_API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "from": f"Last-Mile Tracker <{settings.SENDER_EMAIL}>",
        "to": [to_email],
        "subject": subject,
        "html": body_html
    }

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(url, json=payload, headers=headers)
            if response.status_code in [200, 201]:
                logger.info(f"Notification email dispatched to {to_email} successfully.")
                return True
            else:
                logger.warning(
                    f"Resend returned status {response.status_code}: {response.text}. "
                    f"Falling back to logging content."
                )
                return False
    except Exception as e:
        logger.error(f"Failed to communicate with Resend API: {e}")
        return False
