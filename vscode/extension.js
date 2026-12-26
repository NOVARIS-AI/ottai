const vscode = require('vscode');

exports.activate = (context) => {
  context.subscriptions.push(vscode.commands.registerCommand('ottai.start', () => {
    const script = vscode.workspace.getConfiguration('ottai').get('path');
    if (!script) return vscode.window.showErrorMessage('Set ottai.path to the full path of ottai.py');
    const terminal = vscode.window.createTerminal({ name: 'Ottai', cwd: vscode.workspace.workspaceFolders?.[0]?.uri });
    terminal.show();
    terminal.sendText(`python3 "${script}"`);
  }));
};
