const vscode = require('vscode');

exports.activate = (context) => {
  context.subscriptions.push(vscode.commands.registerCommand('ottai.start', () => {
    const command = vscode.workspace.getConfiguration('ottai').get('path') || 'ottai';
    const terminal = vscode.window.createTerminal({ name: 'Ottai', cwd: vscode.workspace.workspaceFolders?.[0]?.uri });
    terminal.show();
    terminal.sendText(`"${command}"`);
  }));
};
