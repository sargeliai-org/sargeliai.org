import { attachmentPaths, serveAttachment } from '../lib/attachments';

export const getStaticPaths = () => attachmentPaths('pdf');
export const GET = serveAttachment;
